"""Application-owned client for public STARS operations."""

from collections.abc import Callable
from functools import wraps
from typing import ParamSpec, TypeVar

from ..runtime import StarsResources, stars_scope
from ..tools import academic, rooms
from .http import create_public_client


_Params = ParamSpec("_Params")
_Result = TypeVar("_Result")


def _scoped_operation(
    operation: Callable[_Params, _Result], resources: StarsResources
) -> Callable[_Params, _Result]:
    @wraps(operation)
    def call(*args: _Params.args, **kwargs: _Params.kwargs) -> _Result:
        with stars_scope(resources):
            return operation(*args, **kwargs)

    return call


class StarsClient:
    """Share a public HTTP pool and cached responses across STARS operations."""

    def __init__(self) -> None:
        resources = self._resources = StarsResources(create_public_client())
        self.search_courses = _scoped_operation(academic.search_courses, resources)
        self.get_course_metadata = _scoped_operation(
            academic.get_course_metadata, resources
        )
        self.get_prerequisite_tree = _scoped_operation(
            academic.get_prerequisite_tree, resources
        )
        self.get_course_indexes = _scoped_operation(
            academic.get_course_indexes, resources
        )
        self.get_index = _scoped_operation(academic.get_index, resources)
        self.compare_indexes = _scoped_operation(academic.compare_indexes, resources)
        self.find_matching_indexes = _scoped_operation(
            academic.find_matching_indexes, resources
        )
        self.get_graduate_course_schedule = _scoped_operation(
            academic.get_graduate_course_schedule, resources
        )
        self.get_undergraduate_exam_schedule = _scoped_operation(
            academic.get_undergraduate_exam_schedule, resources
        )
        self.find_available_rooms = _scoped_operation(
            rooms.find_available_rooms, resources
        )
        self.get_room_schedule = _scoped_operation(rooms.get_room_schedule, resources)

    def close(self) -> None:
        self._resources.close()
