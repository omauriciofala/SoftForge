import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ProfileFeedAuthorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    email: str
    avatar_url: str | None = None
    job_title: str | None = None
    department: str | None = None
    bio: str | None = None


class ProfileFeedAttachmentUploadResponse(BaseModel):
    storage_file_id: uuid.UUID
    file_name: str
    mime_type: str
    size_bytes: int
    file_url: str


class ProfileFeedAttachmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    storage_file_id: uuid.UUID
    file_name: str
    mime_type: str
    size_bytes: int
    file_url: str
    sort_order: int = 0


class ProfileFeedCommentCreateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000, description="Texto do comentário")


class ProfileFeedCommentResponse(BaseModel):
    id: uuid.UUID
    post_id: uuid.UUID
    content: str
    author: ProfileFeedAuthorResponse
    can_delete: bool = False
    created_at: datetime
    updated_at: datetime


class ProfileFeedPostCreateRequest(BaseModel):
    content: str = Field(default="", max_length=4000, description="Texto da publicação")
    visibility: Literal["workspace", "private"] = Field(
        default="workspace",
        description="Visibilidade no workspace ou privada ao autor",
    )
    attachment_file_ids: list[uuid.UUID] = Field(
        default_factory=list,
        max_length=6,
        description="IDs de StoredFile previamente enviados",
    )


class ProfileFeedPostUpdateRequest(BaseModel):
    content: str | None = Field(default=None, max_length=4000)
    visibility: Literal["workspace", "private"] | None = None


class ProfileFeedPostResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    author: ProfileFeedAuthorResponse
    content: str
    visibility: Literal["workspace", "private"]
    attachments: list[ProfileFeedAttachmentResponse] = Field(default_factory=list)
    likes_count: int = 0
    liked_by_me: bool = False
    comments_count: int = 0
    comments: list[ProfileFeedCommentResponse] = Field(default_factory=list)
    can_edit: bool = False
    can_delete: bool = False
    created_at: datetime
    updated_at: datetime


class ProfileFeedLikeToggleResponse(BaseModel):
    post_id: uuid.UUID
    liked: bool
    likes_count: int


class ProfileFeedActivityResponse(BaseModel):
    id: uuid.UUID
    action: str
    action_label: str
    resource_type: str
    resource_id: str | None = None
    created_at: datetime


class ProfileFeedEntryResponse(BaseModel):
    kind: Literal["post", "activity"]
    id: str
    created_at: datetime
    post: ProfileFeedPostResponse | None = None
    activity: ProfileFeedActivityResponse | None = None


class ProfileFeedResponse(BaseModel):
    items: list[ProfileFeedEntryResponse] = Field(default_factory=list)
    total: int = 0
    total_posts: int = 0
    total_activities: int = 0
    page: int = 1
    page_size: int = 20
    target_user: ProfileFeedAuthorResponse
