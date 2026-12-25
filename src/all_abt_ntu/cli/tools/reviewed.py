"""Which personal tools a person has reviewed, so that later ones start off.

The record is not a choice, so it is kept with the machine's state and not in the
configuration. Without it, only UNRECORDED_TOOLS count as reviewed.
"""

import json
from pathlib import Path

from all_abt_ntu.shared.paths import state_dir

from ..config import ConfigError, write_json

# Never add a tool: it would turn itself on for people who have no record.
UNRECORDED_TOOLS = frozenset(
    """
    careeraxis_auth_status careeraxis_get_opportunity careeraxis_get_record
    careeraxis_search_appointment_topics careeraxis_search_events
    careeraxis_search_internship_jobs careeraxis_search_opportunities
    careeraxis_search_organisations careeraxis_search_resources
    drntu_browse drntu_get_dataset drntu_get_facets drntu_get_item
    drntu_list_bundles drntu_list_files drntu_oai_get_record drntu_oai_identify
    drntu_oai_list_metadata_formats drntu_oai_list_records drntu_oai_list_sets
    drntu_search
    faculty_list_interests faculty_search
    library_download_exam_paper library_get_availability
    library_get_facility_schedule library_get_map_availability library_get_record
    library_list_facilities library_read_exam_paper library_search
    library_search_exam_papers
    mazemap_get_directions mazemap_get_place mazemap_list_buildings
    mazemap_list_campuses mazemap_search_places
    news_get_article news_list_categories news_search
    ntulearn_auth_status ntulearn_download_course ntulearn_download_file
    ntulearn_download_video ntulearn_get_announcements ntulearn_get_calendar
    ntulearn_get_content_attachments ntulearn_get_content_tree
    ntulearn_get_course_contents ntulearn_get_gradebook ntulearn_get_group_members
    ntulearn_get_upcoming ntulearn_list_course_groups ntulearn_list_course_users
    ntulearn_list_courses ntulearn_list_messages ntulearn_read_file_content
    ntulearn_read_message ntulearn_search_all_courses ntulearn_search_course_content
    ntulearn_whats_new
    omnibus_get_arrivals omnibus_get_live_buses omnibus_get_service_status
    omnibus_list_routes omnibus_list_stops
    onestop_auth_status onestop_book_appointment onestop_delete_attachment
    onestop_discard_request_draft onestop_download_attachment
    onestop_get_appointment_slots onestop_get_catalog_item onestop_get_dashboard
    onestop_get_knowledge_article onestop_get_my_request onestop_get_payment_service
    onestop_get_request_activity onestop_get_request_draft onestop_list_attachments
    onestop_list_catalog_categories onestop_list_catalog_items
    onestop_list_my_requests onestop_list_payment_services onestop_prepare_payment
    onestop_prepare_request onestop_reply_to_request onestop_search_form_references
    onestop_search_knowledge onestop_submit_request onestop_take_request_action
    onestop_update_request_draft onestop_upload_attachment
    outlook_archive_message outlook_calendar_view outlook_create_calendar_event
    outlook_create_contact outlook_create_draft outlook_create_task
    outlook_delete_calendar_event outlook_delete_contact outlook_delete_message
    outlook_delete_task outlook_download_attachment outlook_forward_message
    outlook_list_contacts outlook_list_folders outlook_list_inbox
    outlook_list_messages outlook_list_tasks outlook_mark_as_read
    outlook_mark_as_unread outlook_move_message outlook_pin_message
    outlook_read_calendar_event outlook_read_message outlook_read_messages
    outlook_rename_task outlook_reply_message outlook_search_messages
    outlook_send_message outlook_set_task_completion outlook_unpin_message
    outlook_update_calendar_event outlook_update_contact outlook_workspace
    outlook_workspace_action
    service_list_filters service_search
    stars_auth_status stars_compare_indexes stars_find_available_rooms
    stars_find_matching_indexes stars_get_course_indexes stars_get_course_metadata
    stars_get_degree_audit stars_get_graduate_course_schedule stars_get_index
    stars_get_prerequisite_tree stars_get_room_schedule stars_get_stars_planner
    stars_get_undergraduate_exam_schedule stars_save_stars_plan stars_search_courses
    """.split()
)


def review_record() -> Path:
    return state_dir() / "reviewed-tools.json"


def _recorded() -> dict:
    try:
        recorded = json.loads(review_record().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return recorded if isinstance(recorded, dict) else {}


def reviewed_tools(profile: str) -> set[str] | None:
    """The tools reviewed for a profile, or None without a usable record."""
    names = _recorded().get(profile)
    if not isinstance(names, list):
        return None
    return {name for name in names if isinstance(name, str)}


def record_review(profile: str, names: list[str]) -> None:
    try:
        write_json(review_record(), {**_recorded(), profile: names})
    except OSError as error:
        raise ConfigError(
            f"Your tool choices were saved, but not that you reviewed them: {error}. "
            "New tools stay off until you review them again."
        ) from error
