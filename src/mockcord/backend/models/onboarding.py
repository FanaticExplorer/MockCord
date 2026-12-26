from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class OnboardingPromptOption:
    id: int
    title: str
    description: str | None = None
    channel_ids: list[int] = field(default_factory=list)
    role_ids: list[int] = field(default_factory=list)
    emoji_id: int | None = None
    emoji_name: str | None = None
    emoji_animated: bool = False


@dataclass
class OnboardingPrompt:
    id: int
    type: int
    title: str
    options: list[OnboardingPromptOption] = field(default_factory=list)
    single_select: bool = False
    required: bool = False
    in_onboarding: bool = True


@dataclass
class Onboarding:
    prompts: list[OnboardingPrompt] = field(default_factory=list)
    default_channel_ids: list[int] = field(default_factory=list)
    enabled: bool = False
    mode: int = 0
