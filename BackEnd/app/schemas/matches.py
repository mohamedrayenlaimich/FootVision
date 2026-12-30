from typing import List, Optional, Union
from pydantic import BaseModel, ConfigDict, Field


class MatchTeamSchema(BaseModel):
    id: Optional[Union[int, str]] = None
    name: str
    logo: Optional[str] = None

    model_config = ConfigDict(extra="ignore")


class MatchLeagueSchema(BaseModel):
    id: Optional[Union[int, str]] = None
    name: str
    logo: Optional[str] = None
    round: Optional[str] = None

    model_config = ConfigDict(extra="ignore")


class MatchScoreSchema(BaseModel):
    home: Optional[int] = None
    away: Optional[int] = None

    model_config = ConfigDict(extra="ignore")


class NormalizedMatchSchema(BaseModel):
    id: Union[int, str]
    provider: str
    kickoff: str
    kickoff_tunis: str
    match_date: str
    status: str
    status_label: str
    minute: Optional[int] = None
    league: MatchLeagueSchema
    home_team: MatchTeamSchema
    away_team: MatchTeamSchema
    score: MatchScoreSchema = Field(default_factory=MatchScoreSchema)

    model_config = ConfigDict(extra="ignore")


class MatchesResponseSchema(BaseModel):
    timezone: str = "Africa/Tunis"
    count: int = 0
    provider: Optional[str] = None
    date: Optional[str] = None
    from_: Optional[str] = Field(default=None, serialization_alias="from")
    to: Optional[str] = None
    stale: bool = False
    stale_reason: Optional[str] = None
    attribution: str = "Football data by 5DollarFootballAPI"
    matches: List[NormalizedMatchSchema] = Field(default_factory=list)

    model_config = ConfigDict(extra="ignore", populate_by_name=True)
