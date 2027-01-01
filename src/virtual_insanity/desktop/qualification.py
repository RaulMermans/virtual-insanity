"""The one way a model may use the isolated desktop driver: a profile for exactly that setup.

No profile ships with the package and nothing loads one. Whoever passes it states that this
model, on this driver image and this runtime version, passed its qualification.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity import __version__
from virtual_insanity.desktop.host_driver import HostDesktopDriver
from virtual_insanity.desktop.isolated_host import IsolatedHostDriver
from virtual_insanity.execution.autonomy import AutonomyMode
from virtual_insanity.models.base import ModelProviderDescriptor


class ActorQualification(BaseModel):
    """Every field must match at the start of a session. There are no wildcards."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    model_digest: str = Field(min_length=12)
    runtime_version: str = Field(min_length=1)
    driver: Literal["isolated"]  # No native driver can be named here.
    driver_image: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    evidence: tuple[str, ...] = Field(min_length=1)  # Result files of the qualification.

    def mismatch(
        self,
        *,
        model: ModelProviderDescriptor,
        driver: HostDesktopDriver,
        mode: AutonomyMode,
        has_screen_check: bool,
    ) -> str | None:
        """The first reason why this session is not the one that was qualified."""

        if not isinstance(driver, IsolatedHostDriver):
            return "the driver is not the isolated one"
        if self.runtime_version != __version__:
            return "the runtime version differs"
        if (self.provider, self.model_id) != (model.provider, model.model_id):
            return "the model or its provider differs"
        if not model.operational or self.model_digest != model.digest:
            return "the model digest differs or is unknown"
        if self.driver_image != driver.image_id():
            return "the driver image differs"
        if mode is AutonomyMode.DRIVE:
            return "the operator must be asked about risky actions"
        if not has_screen_check:
            return "expect_screen is missing, so nothing could verify the result"
        return None
