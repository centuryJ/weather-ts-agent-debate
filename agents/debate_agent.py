"""
agents/debate_agent.py
辩论专家 Agent

上下文设计：
  - 数据只放在 system_prompt 里传一次，messages 里不含数据
  - Round1: system(提示词+数据) + user(指令)
  - Round2: system(提示词+数据) + user(指令) + assistant(R1回答) + user(新指令)
  - 批次结束后 clear_histories() 清空，下一批次完全隔离

对比之前：
  之前 Round1: system(提示词) + user(数据+指令)
  之前 Round2: system(提示词) + user(数据+所有人R1观点+指令)  ← 数据重复传
  现在 Round1: system(提示词+数据) + user(指令)
  现在 Round2: system(提示词+数据) + user(指令) + assistant(R1回答) + user(其他人观点+指令)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from core.api_client import ChatMessage, UnifiedAPIClient
from core.context_manager import DebateContext, ExpertView
from loguru import logger


@dataclass
class AgentConfig:
    agent_id: str
    name: str
    role: str
    provider: str
    prompt_file: str
    max_tokens: int = 600
    temperature: float = 0.7


class DebateAgent:

    def __init__(self, config: AgentConfig, api_client: UnifiedAPIClient, prompts_dir: str = "prompts"):
        self._cfg    = config
        self._api    = api_client
        self._system = self._load_prompt(prompts_dir)

    async def speak_round1(self, context: DebateContext) -> ExpertView:
        """
        Round1：
          system = 提示词 + 数据（数据只在这里传一次）
          user   = 分析指令（不含数据）

        之前：system(提示词) + user(数据+指令)  → 数据在messages里
        现在：system(提示词+数据) + user(指令)  → 数据在system里，messages干净
        """
        raw_data = context.format_raw_data()

        # 数据放进 system，不放 user
        system_with_data = (
            f"{self._system}\n\n"
            f"【Data to be analyzed】\n{raw_data}"
        )

        user_message = (
            f"Please conduct an independent analysis of the above data from the professional perspective of 「{self._cfg.role}」"
            f"Give your opinions and conclusions. Strictly control it within 100 words.answer in english"
        )

        messages = [ChatMessage(role="user", content=user_message)]

        logger.info(f"  🔍 [Round 1] {self._cfg.name} 解读数据中...")
        response = await self._api.chat(
            messages=messages,
            provider_name=self._cfg.provider,
            system_prompt=system_with_data,
            max_tokens=self._cfg.max_tokens,
            temperature=self._cfg.temperature,
        )

        content = (
            response.content.strip() if response.success
            else f"[{self._cfg.name} 发言失败: {response.error}]"
        )

        # 只保存 user指令 + assistant回答，不保存数据
        context.append_agent_history(self._cfg.agent_id, "user", user_message)
        context.append_agent_history(self._cfg.agent_id, "assistant", content)

        logger.debug(
            f"  ✅ [{self._cfg.name}] R1 latency={response.latency:.1f}s "
            f"tokens={response.usage.get('total_tokens', '?')}"
        )

        return ExpertView(
            round_num=1,
            agent_id=self._cfg.agent_id,
            agent_name=self._cfg.name,
            role=self._cfg.role,
            content=content,
            provider=response.provider,
            latency=response.latency,
            system_prompt=system_with_data,
            user_message=user_message,
        )

    async def speak_round2(self, context: DebateContext) -> ExpertView:
        """
        Round2：
          system   = 提示词 + 数据（和Round1一致，保持上下文）
          messages = [user(R1指令), assistant(R1回答), user(其他人观点+新指令)]

        之前：system(提示词) + user(数据+所有人R1观点+指令)  → 数据重复，无上下文
        现在：system(提示词+数据) + 历史 + user(其他人观点+指令)  → 有上下文，数据不重复
        """
        raw_data = context.format_raw_data()

        # system 和 Round1 保持一致（数据在system里）
        system_with_data = (
            f"{self._system}\n\n"
            f"【Data to be analyzed】\n{raw_data}"
        )

        # 从历史里取 Round1 的 user指令 + assistant回答
        history = context.get_agent_history(self._cfg.agent_id)
        messages = [
            ChatMessage(role=h["role"], content=h["content"])
            for h in history
        ]

        # 只传其他人的观点，不传自己的（模型通过历史已知自己说过什么）
        other_views = "\n\n".join(
            f"▌ {v.agent_name}（{v.role}）：\n{v.content}"
            for v in context.round1_views
            if v.agent_id != self._cfg.agent_id
        )
        ROUND2_TEMPLATE = """Here are Round 1 views from other experts:

        \n{other_views}\n

        You are now in round two of the discussion. Remain in your expert role. Use other experts' views only as background for refinement, not as content to summarize. Write one final short conclusion about the same weather time series.

        Requirements:
        - Keep one single main judgment.
        - Absorb at most two useful points from other experts, but rewrite them as part of your own conclusion.
        - Do not mention expert labels or describe who said what.
        - Use as much information from the time series as possible within the word limit.
        - Integrate at least two or three concrete observed features from the time series, such as temperature evolution, dew-point behavior, pressure tendency, wind change, or data-quality limitations.
        - Use direct observational language unless a technical label is strongly and clearly supported by the time series.
        - Output one paragraph only, 80-100 words.

        Style requirements:
        - The paragraph should read like one expert's finished operational judgment, not a merged summary or paper abstract.
        - Prefer concrete weather signals over abstract academic wording.
        - Describe observed features before assigning atmospheric labels.
        - Prioritize observed changes over process naming.
        - Each sentence should serve one purpose only: main interpretation, key support, or limiting caution.
        - Explain what the time series most likely indicates, what it does not strongly support, and why that matters.

        Opening wording requirements:
        - The paragraph must begin with one of the following:
          1. "The time series is most consistent with..."
          2. "This sequence suggests..."
          3. "The station record shows..."
          4. "This observed sequence is better interpreted as..."
        - Do not begin with "The dataset..."
        - Do not use the word "dataset" anywhere in the paragraph.
        - Treat the source strictly as a time series sample or observational sequence.
        - Before writing the final paragraph, ensure that the first two words are not "The dataset" and that the word "dataset" does not appear anywhere in the output.

        Language refinement requirements:
        - Avoid vague intensifiers such as "significant", "complex", "specific", or similar words unless they add clear observational meaning.
        - Prefer concise wording over inflated phrasing.
        - Do not repeat the same observed signal in different forms within the same paragraph.
        - If temperature, dew point, wind, or pressure has already been described once, do not restate the same point with slightly different wording.
        - Prefer natural forecaster-style wording over formal report wording.
        - Avoid abstract endings such as "process classification" or "atmospheric process interpretation" when a simpler phrase like "signal" or "interpretation" is sufficient.
        - Keep the paragraph compact, with no sentence serving only as stylistic padding.

        Limitation requirements:
        - If you include a caution or limitation, it must be specific to this time series.
        - State one concrete reason for uncertainty, such as suspect observations, short record length, weak pressure tendency, or ambiguous wind shifts.
        - State one specific conclusion that cannot be confidently confirmed from this time series.
        - Do not use generic endings about predictive value, long-term trends, climate patterns, seasonal variability, broader variability, synoptic-scale patterns, weather-system influences, or similar template-like cautions unless they are directly relevant.

        Final-sentence requirements:
        - The last sentence must follow this logic: concrete data limitation -> specific unsupported inference.
        - Do not end with generic caution such as "caution is needed", "avoid over-interpreting", or "limited record length" by itself.
        - The final sentence must name exactly what cannot be confirmed, such as a frontal signal, sustained convective signal, persistent directional flow, or another specific interpretation.
        - The final sentence should explain why that inference is not confirmed, using one concrete limitation from the time series.
        - The final sentence should be short and concrete, ideally one clause for the limitation and one clause for the unsupported inference.

        Additional restrictions:
        - Do not infer regional synoptic settings such as subtropical high pressure, persistent pressure gradients, or air-mass type unless the time series provides strong direct support.
        - Do not infer convective development, shallow mixed layers, temperature inversion, approaching weather systems, precipitation, or similar process labels unless the supporting signals are direct and strong.
        - Do not infer atmospheric stability, atmospheric instability, wind shear, advection, or pressure-gradient forcing unless the support is strong and explicit in the time series.
        - Do not infer atmospheric stability or similar dynamical properties directly from weak pressure changes unless the support is strong and explicit.
        - Do not describe specific wind-direction transitions unless they are persistent and clearly supported by the time series.
        - Prefer restrained wording such as local variability, weak instability signals, boundary-layer adjustment, or short-term transition.
        - Do not use formal statistical wording unless it can be directly expressed as a weather signal.
        - Do not refer to seasonal patterns, long-term trends, broader climate behavior, synoptic-scale patterns, weather-system influences, or future-weather predictability unless those scales are directly relevant to the time series.

        Avoid the following:
        - naming or referencing other experts
        - phrases like "expert A suggests", "according to another expert", or similar wording
        - multiple parallel interpretations
        - academic stacking of technical labels in one sentence
        - formal statistical wording unless directly necessary and clearly explained in weather terms
        - broad terms not clearly supported by the time series, such as "negative correlation", "autocorrelation", "predictability", "surface-based inversion", "frontal passage", "descending air mass", "air-mass classification", "seasonal variability", or "long-term climate trends"
        - vague caution without a stated reason
        - vague unsupported phrases like "specific weather processes"

        Avoid generic ending patterns such as:
        - "caution against over-interpreting the data"
        - "not strong enough to confirm" without naming what
        - "limited record length" without explaining its consequence
        - "specific process classification"
        - "specific atmospheric process"

        Preferred wording:
        - "The time series is most consistent with..."
        - "This sequence suggests..."
        - "The station record shows..."
        - "This observed sequence is better interpreted as..."
        - "The clearest signals are..."
        - "This supports... more than..."
        - "The evidence is not strong enough to confirm..."
        - "However, ... makes it difficult to confirm..."

        Preferred observational wording:
        - "daytime warming and overnight cooling"
        - "moisture varies with the daily cycle"
        - "winds are variable without a persistent directional signal"
        - "pressure changes remain modest"
        - "this supports local short-term variability more than a clearly forced event"
        - "the evidence is not strong enough to confirm a frontal or convective signal"

        Preferred final-sentence wording:
        - "However, the short record and brief wind shifts are not enough to confirm a distinct frontal signal."
        - "However, modest pressure change and variable winds do not provide enough support for a clearly forced convective interpretation."
        - "However, the limited duration of the record makes it difficult to distinguish local variability from a more organized process."

        If stating what is not supported, name the specific unsupported interpretation, such as a frontal signal or convective signal, rather than using vague phrases like "specific weather processes".

        Use this internal structure:
        main interpretation -> two or three concrete signals -> what is not strongly supported -> time-series-specific caution

        Few-shot example:

        Bad example:
        "This record reveals a stable subtropical high-pressure regime with boundary layer instability and potential convective development. Seasonal variability is weak, and the record has limited predictive value for long-term climate behavior."

        Why it is bad:
        - too many large labels
        - weak connection to direct observations
        - generic academic ending
        - over-interprets the time series

        Good example:
        "The time series is most consistent with a regular day-night weather cycle and modest short-term variability rather than a strongly forced event. The clearest signals are daytime warming, higher nighttime moisture, and generally small pressure changes with variable winds. This supports local boundary-layer adjustment more than a distinct frontal or convective interpretation. However, brief wind fluctuations and the limited record make it difficult to confirm any more specific process classification."
        """

        user_message = ROUND2_TEMPLATE.format(other_views=other_views)

        messages.append(ChatMessage(role="user", content=user_message))

        logger.info(f"  💬 [Round 2] {self._cfg.name} 综合观点中...")
        response = await self._api.chat(
            messages=messages,
            provider_name=self._cfg.provider,
            system_prompt=system_with_data,
            max_tokens=self._cfg.max_tokens,
            temperature=self._cfg.temperature,
        )

        content = (
            response.content.strip() if response.success
            else f"[{self._cfg.name} 发言失败: {response.error}]"
        )

        # 追加 Round2 历史
        context.append_agent_history(self._cfg.agent_id, "user", user_message)
        context.append_agent_history(self._cfg.agent_id, "assistant", content)

        logger.debug(
            f"  ✅ [{self._cfg.name}] R2 latency={response.latency:.1f}s "
            f"tokens={response.usage.get('total_tokens', '?')}"
        )

        return ExpertView(
            round_num=2,
            agent_id=self._cfg.agent_id,
            agent_name=self._cfg.name,
            role=self._cfg.role,
            content=content,
            provider=response.provider,
            latency=response.latency,
            system_prompt=system_with_data,
            user_message=user_message,
        )

    def _load_prompt(self, prompts_dir: str) -> str:
        for p in [Path(prompts_dir) / Path(self._cfg.prompt_file).name, Path(self._cfg.prompt_file)]:
            if p.exists():
                return p.read_text(encoding="utf-8").strip()
        logger.warning(f"未找到提示词文件: {self._cfg.prompt_file}，使用默认提示词")
        return (
            f"你是一位专业的数据分析专家，角色是「{self._cfg.role}」，名字是「{self._cfg.name}」。\n"
            f"对给定数据进行专业分析，给出有深度、有逻辑、有依据的观点和结论。\n"
            f"直接输出分析内容，无需自我介绍。"
        )

    @property
    def agent_id(self) -> str:
        return self._cfg.agent_id
