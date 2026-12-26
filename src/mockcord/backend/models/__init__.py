"""Plain dataclass models for the virtual backend's state.

These are deliberately independent of Pycord's model classes: the backend
plays the role of Discord's servers, and only ever speaks to the bot through
wire-format payloads produced by :mod:`mockcord.backend.serializers`.
"""

from .application import Application, InstallParams, IntegrationTypeConfig
from .auditlog import AuditLogEntry
from .automod import AutoModRule
from .channel import Channel, Overwrite, ThreadMetadata
from .expression import GuildEmoji, StandardSticker, Sticker, StickerPack
from .guild import Guild, IncidentsData, WelcomeScreen, WelcomeScreenChannel
from .guild_template import GuildTemplate
from .integration import Integration, IntegrationAccount, IntegrationApplication
from .interaction import Interaction, ResponseKind
from .invite import Invite, InviteTargetUsersJob
from .member import Member
from .message import (
    EPHEMERAL_FLAG,
    AllowedMentions,
    Message,
    MessageSticker,
    Poll,
    PollAnswer,
    Reaction,
    SystemMessageMetadata,
)
from .monetization import SKU, Entitlement, Subscription
from .onboarding import Onboarding, OnboardingPrompt, OnboardingPromptOption
from .presence import (
    ONLINE_PRESENCE_STATUSES,
    PRESENCE_STATUSES,
    Presence,
    outward_presence_status,
)
from .role import Role
from .scheduled_event import ScheduledEvent
from .soundboard import SoundboardSound
from .stage_instance import StageInstance
from .user import User
from .voice import VoiceState
from .webhook import Webhook

__all__ = (
    "EPHEMERAL_FLAG",
    "ONLINE_PRESENCE_STATUSES",
    "PRESENCE_STATUSES",
    "SKU",
    "AllowedMentions",
    "Application",
    "AuditLogEntry",
    "AutoModRule",
    "Channel",
    "Entitlement",
    "Guild",
    "GuildEmoji",
    "GuildTemplate",
    "IncidentsData",
    "InstallParams",
    "Integration",
    "IntegrationAccount",
    "IntegrationApplication",
    "IntegrationTypeConfig",
    "Interaction",
    "Invite",
    "InviteTargetUsersJob",
    "Member",
    "Message",
    "MessageSticker",
    "Onboarding",
    "OnboardingPrompt",
    "OnboardingPromptOption",
    "Overwrite",
    "Poll",
    "PollAnswer",
    "Presence",
    "Reaction",
    "ResponseKind",
    "Role",
    "ScheduledEvent",
    "SoundboardSound",
    "StageInstance",
    "StandardSticker",
    "Sticker",
    "StickerPack",
    "Subscription",
    "SystemMessageMetadata",
    "ThreadMetadata",
    "User",
    "VoiceState",
    "Webhook",
    "WelcomeScreen",
    "WelcomeScreenChannel",
    "outward_presence_status",
)
