"""
LLM Manager — Centralized Groq AI model interaction.
Single-model architecture using Groq free tier.

Model: llama-3.1-8b-instant (fast, free, good at both reasoning + SQL)

NOTE: Groq free tier has a 6000 TPM (tokens per minute) limit.
      We truncate prompts to ~4000 tokens (~16000 chars) to stay under.
"""
import asyncio
import logging
from groq import AsyncGroq
from config import Config

logger = logging.getLogger("nl2sql.llm")

# Groq free tier: 6000 TPM. We cap prompts at ~4000 tokens input + 1500 output.
# Rough approximation: 1 token ≈ 4 chars
MAX_PROMPT_CHARS = 15000
MAX_OUTPUT_TOKENS = 1500


class LLMManager:
    """Manages all LLM calls via Groq API."""

    def __init__(self):
        self.model = Config.GROQ_MODEL
        self.client = AsyncGroq(api_key=Config.GROQ_API_KEY)
        self._reasoning_model = self.model
        self._sql_model = self.model

    def warmup(self):
        """No-op — Groq is cloud-hosted, no local model to warm up."""
        logger.info(f"Using Groq model: {self.model} (cloud-hosted, no warmup needed)")

    @property
    def reasoning_model(self) -> str:
        return self._reasoning_model

    @property
    def sql_model(self) -> str:
        return self._sql_model

    def _truncate_prompt(self, prompt: str) -> str:
        """Truncate prompt to fit within Groq free tier TPM limits."""
        if len(prompt) <= MAX_PROMPT_CHARS:
            return prompt
        # Truncate from the middle (keep beginning context + end instructions)
        keep_start = MAX_PROMPT_CHARS * 2 // 3  # 66% from start
        keep_end = MAX_PROMPT_CHARS // 3          # 33% from end
        truncated = prompt[:keep_start] + "\n\n[...truncated for token limit...]\n\n" + prompt[-keep_end:]
        logger.info(f"Prompt truncated: {len(prompt)} -> {len(truncated)} chars")
        return truncated

    async def generate(self, prompt: str, temperature: float = None,
                       num_ctx: int = None, model: str = None) -> str:
        """Generate text via Groq API with retry on rate limits."""
        model = model or self.model
        temperature = temperature if temperature is not None else Config.SQL_TEMPERATURE
        max_tokens = min(num_ctx or MAX_OUTPUT_TOKENS, MAX_OUTPUT_TOKENS)

        # Truncate prompt to fit free tier TPM
        prompt = self._truncate_prompt(prompt)

        for attempt in range(3):
            try:
                response = await self.client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                return response.choices[0].message.content.strip()
            except Exception as e:
                err_str = str(e).lower()
                if "rate_limit" in err_str or "429" in err_str or "413" in err_str or "too large" in err_str:
                    wait = (attempt + 1) * 12
                    logger.warning(f"Groq rate/size limit hit, waiting {wait}s (attempt {attempt+1}/3)")
                    await asyncio.sleep(wait)
                    # On size errors, truncate more aggressively
                    if "too large" in err_str or "413" in err_str:
                        prompt = prompt[:len(prompt) * 2 // 3]
                        logger.info(f"Further truncated prompt to {len(prompt)} chars")
                    continue
                logger.error(f"Groq API error: {e}")
                raise
        raise Exception("Groq API rate limit exceeded after 3 retries")

    async def reason(self, prompt: str, temperature: float = None,
                     num_ctx: int = None) -> str:
        """Generate using the REASONING model."""
        return await self.generate(
            prompt=prompt,
            temperature=temperature if temperature is not None else Config.COT_TEMPERATURE,
            num_ctx=num_ctx or MAX_OUTPUT_TOKENS,
            model=self.reasoning_model,
        )

    async def generate_sql(self, prompt: str, temperature: float = None,
                           num_ctx: int = None) -> str:
        """Generate using the SQL model."""
        return await self.generate(
            prompt=prompt,
            temperature=temperature if temperature is not None else Config.SQL_TEMPERATURE,
            num_ctx=num_ctx or MAX_OUTPUT_TOKENS,
            model=self.sql_model,
        )

    async def check_available(self) -> bool:
        """Check if Groq API is reachable."""
        try:
            await self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=5,
            )
            return True
        except Exception:
            return False


# Singleton
llm_manager = LLMManager()
