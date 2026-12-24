"""Course rosters and groups visible to the authenticated user."""

from ..contracts import CourseReference, LearnID, Offset, PageSize


from ..client.client import PREFIX, identifier, mapping, model
from ..models import CourseGroups, CourseUsers, Group, Person
from ..parser.response import required, text


# Blackboard fills name fields with these: which name the person chose to display,
# written as GivenName or GIVEN_NAME depending on the endpoint.
_NAME_SETTINGS = {"givenname", "familyname", "othername", "both"}


def _name(value):
    if isinstance(value, str):
        value = value.strip()
        if value and value.casefold().replace("_", "") not in _NAME_SETTINGS:
            return value
    return None


def person(user, user_id=None, role=None):
    name = mapping(user, "name")
    # The class register displays given and family together when the REST
    # profile's preferred display name contains a placeholder such as GivenName.
    display = (
        _name(user.get("preferredDisplayName"))
        or _name(name.get("preferredDisplayName"))
        or _name(user.get("displayName"))
        or " ".join(
            part
            for part in (
                _name(name.get("given")) or _name(user.get("givenName")),
                _name(name.get("family")) or _name(user.get("familyName")),
            )
            if part
        )
    )
    return model(
        Person, id=user_id or required(user, "id"), name=display or None, role=role
    )


async def list_course_users(
    client,
    course_id: CourseReference,
    limit: PageSize = 50,
    offset: Offset = 0,
    refresh: bool = False,
) -> CourseUsers:
    "List course users visible to your account, with their published names and roles. Includes instructors, TAs and students as NTU permits; does not expose raw profiles."
    course_id = await client.resolve_course_id(course_id, refresh)
    rows, next_offset, freshness = await client.list_records(
        f"{PREFIX}/courses/{course_id}/users", limit, offset, refresh, expand="user"
    )
    users = [
        person(mapping(row, "user"), required(row, "userId"), row.get("courseRoleId"))
        for row in rows
    ]
    return model(
        CourseUsers,
        course_id=course_id,
        users=users,
        offset=offset,
        next_offset=next_offset,
        **freshness,
    )


async def list_course_groups(
    client,
    course_id: CourseReference,
    limit: PageSize = 50,
    offset: Offset = 0,
    refresh: bool = False,
) -> CourseGroups:
    "List groups and group sets defined in a course. Use a group's ID with ntulearn_get_group_members; availability remains unknown when NTU omits it."
    course_id = await client.resolve_course_id(course_id, refresh)
    rows, next_offset, freshness = await client.list_records(
        f"{PREFIX}/courses/{course_id}/groups", limit, offset, refresh
    )
    groups = [
        model(
            Group,
            id=required(row, "id"),
            name=required(row, "name"),
            description=text(row.get("description")),
            available=mapping(row, "availability").get("available"),
            parent_id=row.get("parentId"),
            is_group_set=row.get("isGroupSet"),
        )
        for row in rows
    ]
    return model(
        CourseGroups,
        course_id=course_id,
        groups=groups,
        offset=offset,
        next_offset=next_offset,
        **freshness,
    )


async def get_group_members(
    client,
    course_id: CourseReference,
    group_id: LearnID,
    limit: PageSize = 50,
    offset: Offset = 0,
    refresh: bool = False,
) -> CourseUsers:
    "List visible members of a course group through Blackboard's browser membership API. Use a group ID from ntulearn_list_course_groups; a group set may have no direct members."
    group_id = identifier(group_id)
    course_id = await client.resolve_course_id(course_id, refresh)
    rows, next_offset, freshness = await client.list_records(
        f"/learn/api/v1/courses/{course_id}/memberships",
        limit,
        offset,
        refresh,
        groupId=group_id,
        expand="user,courseRole",
        includeCount="true",
    )
    users = [
        person(
            mapping(row, "user"),
            required(row, "userId"),
            mapping(row, "courseRole").get("roleId") or row.get("courseRoleId"),
        )
        for row in rows
    ]
    return model(
        CourseUsers,
        course_id=course_id,
        group_id=group_id,
        users=users,
        offset=offset,
        next_offset=next_offset,
        **freshness,
    )
