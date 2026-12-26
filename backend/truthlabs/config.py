from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every field can be set with an environment variable, e.g. TRUTHLABS_TEXT_CHECKS_PER_HOUR.

    Claude credentials are not here: the Anthropic SDK reads ANTHROPIC_API_KEY itself.
    """

    model_config = SettingsConfigDict(env_prefix="TRUTHLABS_")

    database_url: str = "sqlite+aiosqlite:///./truthlabs.db"
    session_days: int = Field(30, ge=1)

    # Fact-checking
    model: str = "claude-opus-5-6"
    # Lets the API retry a declined request on another Claude model. Turn off for models
    # that have no server-side fallback, such as Claude Haiku.
    model_fallbacks: bool = True
    # Use a model on your own hardware instead of Claude: the address of a server that offers
    # OpenAI's API, such as http://localhost:11434/v1 for Ollama. `model` is then its model name.
    local_llm_url: str = ""
    local_llm_key: str = ""
    # How long a reasoning model thinks before it answers: none, low, medium or high. Empty leaves
    # it to the model server.
    local_llm_reasoning: str = ""
    # The SearXNG server that a local model searches with. Claude has its own search.
    search_url: str = ""
    # Open the pages that the search finds, instead of relying on its short snippets.
    read_pages: bool = False
    max_claims: int = Field(8, ge=1)
    max_searches_per_claim: int = Field(4, ge=1)
    # How thoroughly a claim is checked. `simple`: one round of research, then a judge. `full`: a
    # planner, two researchers on opposite sides, a judge and a reviewer. `auto`: simple first, and
    # full if the sources disagree or are too few.
    workflow: Literal["simple", "auto", "full"] = "simple"
    # Claims researched at the same time, across all users.
    max_parallel_claims: int = Field(6, ge=1)
    max_text_chars: int = Field(20_000, ge=1)

    # Transcription. Any faster-whisper model name, or a path to a converted model folder.
    whisper_model: str = "small"
    whisper_device: str = "auto"
    whisper_compute_type: str = "default"
    max_audio_bytes: int = Field(25 * 1024 * 1024, ge=1)
    max_audio_seconds: int = Field(15 * 60, ge=1)

    # Limits per user
    text_checks_per_hour: int = Field(20, ge=1)
    audio_checks_per_hour: int = Field(5, ge=1)
    # How long the extension may listen to a playing tab. 0 turns listening off.
    live_minutes_per_hour: int = Field(15, ge=0)
    # Turn off once everyone has an account, so that strangers cannot spend your API credit.
    # `python -m truthlabs.users` can still add people.
    allow_signups: bool = True
    # Limits per IP address
    signins_per_15_minutes: int = Field(10, ge=1)
    signups_per_day: int = Field(5, ge=1)

    @model_validator(mode="after")
    def _local_model_is_complete(self):
        if self.local_llm_url and not (self.search_url and "model" in self.model_fields_set):
            raise ValueError(
                "TRUTHLABS_LOCAL_LLM_URL also needs TRUTHLABS_MODEL and TRUTHLABS_SEARCH_URL."
            )
        return self
