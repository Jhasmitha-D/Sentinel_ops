"""Which model serves each provider and slot, what it costs, and how its adapter is built."""

from decimal import Decimal

from app.core.config import Settings
from app.core.providers.azure_ocr import AzureOcrProvider
from app.core.providers.base import Provider, ProviderError
from app.core.providers.fake import FakeProvider
from app.core.providers.gemini import GeminiProvider
from app.core.providers.lm_studio import LMStudioProvider
from app.core.providers.openai import OpenAIProvider

VECTOR_SIZES = {"openai": 1536, "gemini": 768, "lm_studio": 768}
_MILLION = Decimal(1_000_000)


def chat_model(settings: Settings, provider: str, slot: str) -> str:
    """slot is low or strong."""
    return getattr(settings, f"{provider}_chat_model_{slot}")


def embedding_model(settings: Settings, provider: str) -> str:
    return getattr(settings, f"{provider}_embedding_model")


def similarity(settings: Settings, provider: str) -> float:
    return getattr(settings, f"similarity_{provider}")


def cost(settings: Settings, provider: str, model: str, tokens_in: int, tokens_out: int = 0) -> Decimal:
    """USD for a call. Gemini's free tier and LM Studio cost nothing."""
    if provider != "openai":
        return Decimal(0)
    price = settings.model_prices[model]
    return (price["input"] * tokens_in + price["output"] * tokens_out) / _MILLION


def build_provider(name: str, settings: Settings) -> Provider:
    """Create the adapter for an organisation's provider. It never substitutes another one."""
    if settings.ai_provider_fake:
        return FakeProvider(settings.app_env, name)
    effort, timeout = settings.reasoning_effort, settings.provider_timeout_seconds
    if name == "openai" and settings.openai_api_key:
        return OpenAIProvider(settings.openai_api_key, effort=effort, timeout=timeout)
    if name == "gemini" and settings.gemini_api_key:
        return GeminiProvider(settings.gemini_api_key, effort=effort, timeout=timeout)
    if name == "lm_studio" and settings.lm_studio_base_url:
        return LMStudioProvider(settings.lm_studio_base_url, settings.app_env)
    raise ProviderError(f"{name} is not configured on this server")


def build_azure_ocr(settings: Settings) -> AzureOcrProvider:
    if not (settings.azure_ocr_endpoint and settings.azure_ocr_key):
        raise ProviderError("Azure Document Intelligence is not configured on this server")
    return AzureOcrProvider(settings.azure_ocr_endpoint, settings.azure_ocr_key)
