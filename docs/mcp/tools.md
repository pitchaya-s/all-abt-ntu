# MCP tools

The local MCP server runs with `ntu mcp` and requires the `mcp` package extra. MCP setup and tool management also require the `cli` extra. The hosted server provides public, read-only tools. Personal tools require the personal profile. Choose a tool name for its input and output details. The credentials column describes whether the tool reads saved credentials. Use the terminal reference for direct commands. [CLI command reference](../cli/commands.md)

## STARS

| Tool | Purpose | Credentials |
| --- | --- | --- |
| [`stars_search_courses`](../services/stars/mcp/courses.md#stars_search_courses) | Find undergraduate courses by partial code or title keywords in a published term | No |
| [`stars_get_course_metadata`](../services/stars/mcp/courses.md#stars_get_course_metadata) | Course name, AUs, prerequisites, description, and term metadata | No |
| [`stars_get_prerequisite_tree`](../services/stars/mcp/courses.md#stars_get_prerequisite_tree) | Explore a course's prerequisites and dependent courses with separate depth limits | No |
| [`stars_get_course_indexes`](../services/stars/mcp/indexes.md#stars_get_course_indexes) | Paginated indexes with schedules, vacancies, and waitlist lengths | No |
| [`stars_get_index`](../services/stars/mcp/indexes.md#stars_get_index) | One index's complete schedule, vacancies, and waitlist length | No |
| [`stars_compare_indexes`](../services/stars/mcp/indexes.md#stars_compare_indexes) | Shared sessions, index-specific sessions, and optional clash checks | No |
| [`stars_find_matching_indexes`](../services/stars/mcp/indexes.md#stars_find_matching_indexes) | Filter by days, times, lesson types, teaching weeks, and supplied schedule clashes | No |
| [`stars_get_graduate_course_schedule`](../services/stars/mcp/courses.md#stars_get_graduate_course_schedule) | Graduate course class groups and scheduled sessions | No |
| [`stars_get_undergraduate_exam_schedule`](../services/stars/mcp/courses.md#stars_get_undergraduate_exam_schedule) | Undergraduate exam date, time, duration, and published-term notice | No |
| [`stars_find_available_rooms`](../services/stars/mcp/rooms.md#stars_find_available_rooms) | Teaching-observed rooms with no scheduled classes in a time/week window | No |
| [`stars_get_room_schedule`](../services/stars/mcp/rooms.md#stars_get_room_schedule) | Courses, indexes and lessons using a room | No |
| [`stars_auth_status`](../services/stars/mcp/personal.md#stars_auth_status) | Whether optional WISH credentials are configured and a session has been verified | No |
| [`stars_get_stars_planner`](../services/stars/mcp/personal.md#stars_get_stars_planner) | Your registered courses and saved Plans 1–3 with timetables | Yes |
| [`stars_get_degree_audit`](../services/stars/mcp/personal.md#stars_get_degree_audit) | Your AU requirements, results, and registered courses | Yes |
| [`stars_save_stars_plan`](../services/stars/mcp/personal.md#stars_save_stars_plan) | Replace a saved plan's course/index list and verify the saved result | Yes |

See the [STARS guide](../services/stars/mcp/index.md) for details, parameters, and limitations.

## NTULearn

| Tool | Purpose | Credentials |
| --- | --- | --- |
| [`ntulearn_auth_status`](../services/ntulearn/mcp/courses.md#ntulearn_auth_status) | Credential configuration and last verified session | No |
| [`ntulearn_list_courses`](../services/ntulearn/mcp/courses.md#ntulearn_list_courses) | Your enrolled courses and organizations, with availability and IDs | Yes |
| [`ntulearn_get_course_contents`](../services/ntulearn/mcp/courses.md#ntulearn_get_course_contents) | One level of course content, with 'parent_id' to open a folder | Yes |
| [`ntulearn_get_announcements`](../services/ntulearn/mcp/activity.md#ntulearn_get_announcements) | Published announcements for one course | Yes |
| [`ntulearn_get_calendar`](../services/ntulearn/mcp/activity.md#ntulearn_get_calendar) | Calendar entries and published deadlines | Yes |
| [`ntulearn_get_gradebook`](../services/ntulearn/mcp/activity.md#ntulearn_get_gradebook) | Gradebook columns and your own visible scores and status | Yes |
| [`ntulearn_get_content_attachments`](../services/ntulearn/mcp/files.md#ntulearn_get_content_attachments) | Attached files for a leaf content item | Yes |
| [`ntulearn_get_upcoming`](../services/ntulearn/mcp/activity.md#ntulearn_get_upcoming) | All calendar pages across enrolled or selected courses | Yes |
| [`ntulearn_read_file_content`](../services/ntulearn/mcp/files.md#ntulearn_read_file_content) | Read PDF, Office, and text attachments inline | Yes |
| [`ntulearn_list_messages`](../services/ntulearn/mcp/people.md#ntulearn_list_messages) | List inbox or sent messages from course conversations | Yes |
| [`ntulearn_read_message`](../services/ntulearn/mcp/people.md#ntulearn_read_message) | Full message body and published conversation recipients | Yes |
| [`ntulearn_list_course_users`](../services/ntulearn/mcp/people.md#ntulearn_list_course_users) | Visible course users and their roles | Yes |
| [`ntulearn_list_course_groups`](../services/ntulearn/mcp/people.md#ntulearn_list_course_groups) | Course groups and group sets | Yes |
| [`ntulearn_get_group_members`](../services/ntulearn/mcp/people.md#ntulearn_get_group_members) | Visible members of a course group | Yes |
| [`ntulearn_search_course_content`](../services/ntulearn/mcp/courses.md#ntulearn_search_course_content) | Recursive substring search within one course | Yes |
| [`ntulearn_search_all_courses`](../services/ntulearn/mcp/courses.md#ntulearn_search_all_courses) | Search course content with course IDs and breadcrumbs | Yes |
| [`ntulearn_get_content_tree`](../services/ntulearn/mcp/courses.md#ntulearn_get_content_tree) | Nested course content tree bounded by depth and size | Yes |
| [`ntulearn_whats_new`](../services/ntulearn/mcp/activity.md#ntulearn_whats_new) | Recent announcements, upcoming events, and grade snapshots | Yes |
| [`ntulearn_download_file`](../services/ntulearn/mcp/files.md#ntulearn_download_file) | Save an attachment to a new, explicit local file path | Yes |
| [`ntulearn_download_video`](../services/ntulearn/mcp/files.md#ntulearn_download_video) | Save a Kaltura video embedded in a course content item | Yes |
| [`ntulearn_download_course`](../services/ntulearn/mcp/files.md#ntulearn_download_course) | Download course attachments into local folders | Yes |

See the [NTULearn guide](../services/ntulearn/mcp/index.md) for details, parameters, and limitations.

## Microsoft sign-in

| Tool | Purpose | Credentials |
| --- | --- | --- |
| `microsoft_auth_start` | Open Microsoft sign-in through Outlook, which the Student Intranet and InPlace reuse. When Microsoft asks for Authenticator approval, return the prompt and number to show the user. Accepts optional `remember` (default `false`) | Yes |
| `microsoft_auth_status` | Report the local sign-in state, any pending approval prompt, and whether an account has a saved profile | Yes |
| `microsoft_auth_logout` | Remove the saved Microsoft profile | Yes |

These tools are not chosen separately: they are on whenever any Student Intranet, InPlace or Outlook tool is on, and off when every one of them is off. With `tools.write` set to `false`, only `microsoft_auth_status` stays on. A response can contain `state`, `method`, `approval_number`, `prompt`, `next_step`, `remembered`, and an `error` message. `remembered` describes the saved profile. Microsoft can require a fresh sign-in before that profile can be used again.

When the state is `approval_required`, the client shows the user `prompt`, which includes the number to enter in Microsoft Authenticator when Microsoft displays one. `next_step` tells the AI client to show the prompt and end its turn, because many clients display nothing while tools are still being called. The sign-in keeps waiting for three minutes from when the prompt appears. After the user says they approved, the client calls `microsoft_auth_status`, which waits up to 20 seconds for the sign-in to finish and then reports the result. The number is useful only together with the user's phone. Other verification methods, such as a code or CAPTCHA, cannot be completed through MCP and are reported with their `method` and an `error`.

The local server reads the OS keyring while signing in. Passwords, verification codes, and cookies stay local and are never accepted as tool arguments. [Shared Microsoft sign-in](../cli/auth.md#remember-microsoft-sign-in)

## Student Intranet

[Student Intranet MCP guide](../services/intranet/mcp/index.md)

| Tool | Purpose | Credentials |
| --- | --- | --- |
| [`intranet_search`](../services/intranet/mcp/index.md) | Search the Student Intranet's pages, documents, events and sites by words, kind, site, file type and date | Yes |
| [`intranet_list_filters`](../services/intranet/mcp/index.md) | List the site paths, kinds, file types and E-Services values the other intranet tools accept | Yes |
| [`intranet_list_sites`](../services/intranet/mcp/index.md) | List the office, school and programme sites under the Student Intranet | Yes |
| [`intranet_list_eservices`](../services/intranet/mcp/index.md) | List the E-Services catalogue of student applications and systems, filtered by words, category, school or office | Yes |
| [`intranet_get_navigation`](../services/intranet/mcp/index.md) | Read the Student Intranet's top and side menus with their addresses | Yes |
| [`intranet_list_pages`](../services/intranet/mcp/index.md) | List the pages of the intranet or of one site, newest change first | Yes |
| [`intranet_list_documents`](../services/intranet/mcp/index.md) | List the folders and files of one document folder | Yes |
| [`intranet_read_page`](../services/intranet/mcp/index.md) | Read an intranet page's text and links | Yes |
| [`intranet_read_document`](../services/intranet/mcp/index.md) | Read the text of a PDF, Word, PowerPoint, Excel or text document | Yes |
| [`intranet_list_events`](../services/intranet/mcp/index.md) | List events that offices and schools publish, earliest first, in Singapore time | Yes |
| [`intranet_download_file`](../services/intranet/mcp/index.md) | Save an intranet file to a new local file inside the download directory | Yes |

These tools are new to the personal profile and stay off until you review them with [`ntu update`](../cli/index.md). They use the shared [Microsoft sign-in](#microsoft-sign-in).

## InPlace

[InPlace MCP guide](../services/inplace/mcp/index.md)

| Tool | Purpose | Credentials |
| --- | --- | --- |
| [`inplace_get_overview`](../services/inplace/mcp/index.md) | Show InPlace to-do items, notifications, and counts of opportunities and confirmed placements | Yes |
| [`inplace_list_filters`](../services/inplace/mcp/index.md) | List the opportunity types and tags to filter by, and the other accepted values | Yes |
| [`inplace_list_opportunities`](../services/inplace/mcp/index.md) | List placement and volunteering opportunities by words, type, tags, application period and start date | Yes |
| [`inplace_get_opportunity`](../services/inplace/mcp/index.md) | Open one opportunity's description, rules, contacts and attachments; InPlace then shows it as Viewed | Yes |
| [`inplace_shortlist_opportunity`](../services/inplace/mcp/index.md) | Add an opportunity to your shortlist or take it off; it does not apply | Yes |
| [`inplace_get_requirements`](../services/inplace/mcp/index.md) | Show the hours your programme requires, completed and allocated | Yes |
| [`inplace_list_placements`](../services/inplace/mcp/index.md) | List confirmed placements and applications by status | Yes |
| [`inplace_list_calendar`](../services/inplace/mcp/index.md) | List placement days, engagements and appointments in Singapore time | Yes |
| [`inplace_list_documents`](../services/inplace/mcp/index.md) | List shared documents such as placement letters | Yes |
| [`inplace_read_file`](../services/inplace/mcp/index.md) | Read the text of a shared document or an opportunity's attachment | Yes |
| [`inplace_download_file`](../services/inplace/mcp/index.md) | Save a shared document or an attachment to a new local file inside the download directory | Yes |

These tools are new to the personal profile and stay off until you review them with [`ntu update`](../cli/index.md). They use the shared [Microsoft sign-in](#microsoft-sign-in).

## Outlook

[Outlook MCP guide](../services/outlook/mcp/index.md) · [Data types](../services/outlook/mcp/types.md)

| Tool | Purpose | Credentials |
| --- | --- | --- |
| [`outlook_list_inbox`](../services/outlook/mcp/mail.md#outlook_list_inbox) | List message rows in the Focused or Other tab of the Outlook inbox | Yes |
| [`outlook_list_folders`](../services/outlook/mcp/mail.md#outlook_list_folders) | List Outlook folders from the visible folder tree | Yes |
| [`outlook_list_messages`](../services/outlook/mcp/mail.md#outlook_list_messages) | List message rows in an Outlook folder by name or path | Yes |
| [`outlook_search_messages`](../services/outlook/mcp/mail.md#outlook_search_messages) | Search every Outlook folder, or one folder, using Outlook's search box | Yes |
| [`outlook_read_message`](../services/outlook/mcp/mail.md#outlook_read_message) | Read every message of a conversation with its body, recipients, attachments and links | Yes |
| [`outlook_read_messages`](../services/outlook/mcp/mail.md#outlook_read_messages) | Read up to 10 conversations in one call, each with its own result or error | Yes |
| [`outlook_mark_as_read`](../services/outlook/mcp/mail.md#outlook_mark_as_read) | Mark the selected Outlook message or conversation as read | Yes |
| [`outlook_mark_as_unread`](../services/outlook/mcp/mail.md#outlook_mark_as_unread) | Mark the selected Outlook message or conversation as unread | Yes |
| [`outlook_pin_message`](../services/outlook/mcp/mail.md#outlook_pin_message) | Pin the selected Outlook message or conversation to the top of its folder | Yes |
| [`outlook_unpin_message`](../services/outlook/mcp/mail.md#outlook_unpin_message) | Unpin the selected Outlook message or conversation | Yes |
| [`outlook_move_message`](../services/outlook/mcp/mail.md#outlook_move_message) | Move the selected Outlook message to a folder of the mailbox, given by its name | Yes |
| [`outlook_archive_message`](../services/outlook/mcp/mail.md#outlook_archive_message) | Move the selected Outlook message or conversation to Archive | Yes |
| [`outlook_delete_message`](../services/outlook/mcp/mail.md#outlook_delete_message) | Move the selected Outlook message or conversation to Deleted Items | Yes |
| [`outlook_reply_message`](../services/outlook/mcp/mail.md#outlook_reply_message) | Send a plain-text reply | Yes |
| [`outlook_forward_message`](../services/outlook/mcp/mail.md#outlook_forward_message) | Forward the selected Outlook message to the reviewed recipients | Yes |
| [`outlook_create_draft`](../services/outlook/mcp/mail.md#outlook_create_draft) | Save a new plain-text message to Outlook Drafts | Yes |
| [`outlook_download_attachment`](../services/outlook/mcp/mail.md#outlook_download_attachment) | Download the named attachment from the selected message to a new local file | Yes |
| [`outlook_send_message`](../services/outlook/mcp/mail.md#outlook_send_message) | Send a plain-text Outlook email to the reviewed recipients | Yes |
| [`outlook_calendar_view`](../services/outlook/mcp/calendar.md#outlook_calendar_view) | Open the calendar and return the visible event labels and calendar controls | Yes |
| [`outlook_read_calendar_event`](../services/outlook/mcp/calendar.md#outlook_read_calendar_event) | Read a visible appointment's current title, dates, times, and time zones | Yes |
| [`outlook_create_calendar_event`](../services/outlook/mcp/calendar.md#outlook_create_calendar_event) | Create a personal Outlook appointment in the calendar's time zone | Yes |
| [`outlook_update_calendar_event`](../services/outlook/mcp/calendar.md#outlook_update_calendar_event) | Update the title and times of a selected personal Outlook appointment | Yes |
| [`outlook_delete_calendar_event`](../services/outlook/mcp/calendar.md#outlook_delete_calendar_event) | Delete a selected personal Outlook appointment | Yes |
| [`outlook_list_contacts`](../services/outlook/mcp/people.md#outlook_list_contacts) | List the visible personal contact names in Outlook People | Yes |
| [`outlook_create_contact`](../services/outlook/mcp/people.md#outlook_create_contact) | Create a personal Outlook contact from the reviewed name and email | Yes |
| [`outlook_update_contact`](../services/outlook/mcp/people.md#outlook_update_contact) | Update a named personal contact using the supplied fields | Yes |
| [`outlook_delete_contact`](../services/outlook/mcp/people.md#outlook_delete_contact) | Delete the selected personal Outlook contact | Yes |
| [`outlook_list_tasks`](../services/outlook/mcp/tasks.md#outlook_list_tasks) | Open a Microsoft To Do list and show its visible tasks and controls | Yes |
| [`outlook_create_task`](../services/outlook/mcp/tasks.md#outlook_create_task) | Create a task in the selected Microsoft To Do list | Yes |
| [`outlook_rename_task`](../services/outlook/mcp/tasks.md#outlook_rename_task) | Rename a task identified by its title in a Microsoft To Do list | Yes |
| [`outlook_set_task_completion`](../services/outlook/mcp/tasks.md#outlook_set_task_completion) | Mark a selected Microsoft To Do task as complete or reopen it | Yes |
| [`outlook_delete_task`](../services/outlook/mcp/tasks.md#outlook_delete_task) | Delete a selected task from its Microsoft To Do list | Yes |
| [`outlook_workspace`](../services/outlook/mcp/workspace.md#outlook_workspace) | Open an Outlook workspace and inspect named controls | Yes |
| [`outlook_workspace_action`](../services/outlook/mcp/workspace.md#outlook_workspace_action) | Operate one named Outlook control and read the result | Yes |

## CareerAxis

| Tool | Purpose | Credentials |
| --- | --- | --- |
| [`careeraxis_auth_status`](../services/careeraxis/mcp/index.md#careeraxis_auth_status) | Report keyring availability and whether this process has verified CareerAxis login | No |
| [`careeraxis_search_opportunities`](../services/careeraxis/mcp/index.md#careeraxis_search_opportunities) | Search NTU jobs and internship postings by keyword; follow 'has_next_page' | Yes |
| [`careeraxis_get_opportunity`](../services/careeraxis/mcp/index.md#careeraxis_get_opportunity) | Read visible posting text and HTTPS application links from a returned CareerAxis URL | Yes |
| [`careeraxis_search_events`](../services/careeraxis/mcp/index.md#careeraxis_search_events) | Search events by keyword | Yes |
| [`careeraxis_search_resources`](../services/careeraxis/mcp/index.md#careeraxis_search_resources) | Search career guides, training, and downloadable resources | Yes |
| [`careeraxis_search_organisations`](../services/careeraxis/mcp/index.md#careeraxis_search_organisations) | Search employer profiles, optionally requiring current opportunities | Yes |
| [`careeraxis_search_appointment_topics`](../services/careeraxis/mcp/index.md#careeraxis_search_appointment_topics) | Find career coaching topics, including interview practice and resume critique | Yes |
| [`careeraxis_search_internship_jobs`](../services/careeraxis/mcp/index.md#careeraxis_search_internship_jobs) | Search the Internship workgroup job board | Yes |
| [`careeraxis_get_record`](../services/careeraxis/mcp/index.md#careeraxis_get_record) | Read details for returned events, resources, employers, appointment topics, or Internship postings | Yes |

See the [CareerAxis guide](../services/careeraxis/mcp/index.md) for details, parameters, and limitations.

## MazeMap

| Tool | Purpose | Credentials |
| --- | --- | --- |
| [`mazemap_list_campuses`](../services/mazemap/mcp/index.md#mazemap_list_campuses) | NTU campuses and their map IDs | No |
| [`mazemap_list_buildings`](../services/mazemap/mcp/index.md#mazemap_list_buildings) | Buildings and floor IDs, names, and levels | No |
| [`mazemap_search_places`](../services/mazemap/mcp/index.md#mazemap_search_places) | Find rooms, venues, and amenities by code or name | No |
| [`mazemap_get_place`](../services/mazemap/mcp/index.md#mazemap_get_place) | One place's location, aliases, building, and floor | No |
| [`mazemap_get_directions`](../services/mazemap/mcp/index.md#mazemap_get_directions) | Walking instructions, distance, time, and accessibility | No |

See the [MazeMap guide](../services/mazemap/mcp/index.md) for details, parameters, and limitations.

## DR-NTU

| Tool | Purpose | Credentials |
| --- | --- | --- |
| [`drntu_search`](../services/drntu/mcp/repository.md#drntu_search) | Find publications by keywords, repository scope, and facet filters | No |
| [`drntu_get_item`](../services/drntu/mcp/repository.md#drntu_get_item) | Published metadata, abstracts, citations, and rights | No |
| [`drntu_browse`](../services/drntu/mcp/repository.md#drntu_browse) | Explore communities, subcommunities, and collections | No |
| [`drntu_get_facets`](../services/drntu/mcp/repository.md#drntu_get_facets) | Available search filters, values, and result counts | No |
| [`drntu_list_bundles`](../services/drntu/mcp/repository.md#drntu_list_bundles) | An item's file groups, including original documents | No |
| [`drntu_list_files`](../services/drntu/mcp/repository.md#drntu_list_files) | File names, sizes, checksums, rights, and content links | No |
| [`drntu_get_dataset`](../services/drntu/mcp/repository.md#drntu_get_dataset) | Published dataset metadata, versions, and file inventories | No |
| [`drntu_oai_identify`](../services/drntu/mcp/oai.md#drntu_oai_identify) | Repository identity, date precision, and deletion policy | No |
| [`drntu_oai_list_metadata_formats`](../services/drntu/mcp/oai.md#drntu_oai_list_metadata_formats) | Available OAI metadata formats and schemas | No |
| [`drntu_oai_list_sets`](../services/drntu/mcp/oai.md#drntu_oai_list_sets) | OAI collection and community sets | No |
| [`drntu_oai_list_records`](../services/drntu/mcp/oai.md#drntu_oai_list_records) | Metadata or identifiers filtered by modification date and set | No |
| [`drntu_oai_get_record`](../services/drntu/mcp/oai.md#drntu_oai_get_record) | One record by its OAI identifier | No |

See the [DR-NTU guide](../services/drntu/mcp/index.md) for details, parameters, and limitations.

## Library

| Tool | Purpose | Credentials |
| --- | --- | --- |
| [`library_search`](../services/library/mcp/index.md#library_search) | Search OneSearch by keywords, title, author, ISBN, or resource type | No |
| [`library_get_record`](../services/library/mcp/index.md#library_get_record) | Bibliographic metadata, identifiers, descriptions, and access links | No |
| [`library_get_availability`](../services/library/mcp/index.md#library_get_availability) | Physical holdings and institutional full-text service links | No |
| [`library_list_facilities`](../services/library/mcp/index.md#library_list_facilities) | Library facilities, floor maps, and closure notices | No |
| [`library_get_map_availability`](../services/library/mcp/index.md#library_get_map_availability) | Seat and room statuses at a Singapore date and time | No |
| [`library_get_facility_schedule`](../services/library/mcp/index.md#library_get_facility_schedule) | Daily room and seat time grids and facility descriptions | Yes |

See the [Library guide](../services/library/mcp/index.md) for details, parameters, and limitations.

## Faculty

| Tool | Purpose | Credentials |
| --- | --- | --- |
| [`faculty_search`](../services/faculty/mcp/index.md#faculty_search) | Find faculty by name or research interest, with public profile details | No |
| [`faculty_list_interests`](../services/faculty/mcp/index.md#faculty_list_interests) | Research-interest labels and IDs for faculty search | No |

See the [Faculty guide](../services/faculty/mcp/index.md) for details, parameters, and limitations.

## News

| Tool | Purpose | Credentials |
| --- | --- | --- |
| [`news_search`](../services/news/mcp/index.md#news_search) | Search news by keyword, category, and latest or oldest order | No |
| [`news_list_categories`](../services/news/mcp/index.md#news_list_categories) | Published news category labels and filter IDs | No |
| [`news_get_article`](../services/news/mcp/index.md#news_get_article) | Read an article's text in bounded chunks | No |

See the [News guide](../services/news/mcp/index.md) for details, parameters, and limitations.

## NTU Omnibus

| Tool | Purpose | Credentials |
| --- | --- | --- |
| [`omnibus_get_live_buses`](../services/omnibus/mcp/index.md#omnibus_get_live_buses) | Current positions for an NTU shuttle route | No |
| [`omnibus_list_routes`](../services/omnibus/mcp/index.md#omnibus_list_routes) | Shuttle route names and published colors | No |
| [`omnibus_list_stops`](../services/omnibus/mcp/index.md#omnibus_list_stops) | Search NTU shuttle and LTA stop associations | No |
| [`omnibus_get_arrivals`](../services/omnibus/mcp/index.md#omnibus_get_arrivals) | NTU shuttle and LTA arrival estimates, including services 179 and 199 when present in the feed | No |
| [`omnibus_get_service_status`](../services/omnibus/mcp/index.md#omnibus_get_service_status) | Shuttle schedules, special-day flags, and temporary notices | No |

See the [NTU Omnibus guide](../services/omnibus/mcp/index.md) for details, parameters, and limitations.

## Campus services

| Tool | Purpose | Credentials |
| --- | --- | --- |
| [`service_search`](../services/campus-services/mcp/index.md#service_search) | Find food outlets, shops, clinics, and services with hours and contacts | No |
| [`service_list_filters`](../services/campus-services/mcp/index.md#service_list_filters) | Official directory type and category filter IDs | No |

See the [Campus services guide](../services/campus-services/mcp/index.md) for details, parameters, and limitations.

## One Stop @ SAC

| Tool | Purpose | Credentials |
| --- | --- | --- |
| [`onestop_auth_status`](../services/one-stop/mcp/catalog.md#onestop_auth_status) | Credential availability and last verified session | No |
| [`onestop_list_catalog_categories`](../services/one-stop/mcp/catalog.md#onestop_list_catalog_categories) | Visible service categories and subcategories | Yes |
| [`onestop_list_catalog_items`](../services/one-stop/mcp/catalog.md#onestop_list_catalog_items) | Catalog search, category browsing, and popular services | Yes |
| [`onestop_get_catalog_item`](../services/one-stop/mcp/catalog.md#onestop_get_catalog_item) | Form instructions and fields, excluding personal defaults | Yes |
| [`onestop_search_knowledge`](../services/one-stop/mcp/knowledge.md#onestop_search_knowledge) | Search student knowledge articles | Yes |
| [`onestop_get_knowledge_article`](../services/one-stop/mcp/knowledge.md#onestop_get_knowledge_article) | Read article text and links | Yes |
| [`onestop_list_my_requests`](../services/one-stop/mcp/requests.md#onestop_list_my_requests) | Your open/closed cases and requests, with coverage information | Yes |
| [`onestop_get_my_request`](../services/one-stop/mcp/requests.md#onestop_get_my_request) | Visible fields, answers and stages for verified own requests/items | Yes |
| [`onestop_get_request_draft`](../services/one-stop/mcp/requests.md#onestop_get_request_draft) | Inspect a local catalog draft's current visible fields, caller-supplied values, choices, missing requirements, native actions and any submission receipt | Yes |
| [`onestop_search_form_references`](../services/one-stop/mcp/requests.md#onestop_search_form_references) | Search a visible reference question using its native picker and original reference qualifier | Yes |
| [`onestop_get_dashboard`](../services/one-stop/mcp/account.md#onestop_get_dashboard) | Read your One Stop homepage announcements, actions/payment links, upcoming appointments and popular links | Yes |
| [`onestop_list_announcements`](../services/one-stop/mcp/account.md#onestop_list_announcements) | Read One Stop announcements, summaries and links from the native announcements collection with local pagination | Yes |
| [`onestop_list_my_actions`](../services/one-stop/mcp/account.md#onestop_list_my_actions) | Read your One Stop to-do/billing actions and their published due dates and payment links | Yes |
| [`onestop_list_popular_links`](../services/one-stop/mcp/account.md#onestop_list_popular_links) | List links on One Stop's Popular Sites page, preserving native catalog, knowledge and external destinations | Yes |
| [`onestop_get_profile`](../services/one-stop/mcp/account.md#onestop_get_profile) | Read your own displayed profile fields, editable flags, preferences/choices, notification setting and picture-upload capability | Yes |
| [`onestop_list_payment_services`](../services/one-stop/mcp/commerce.md#onestop_list_payment_services) | Search/browse services in the student's native payment directory, preserving its active/category/access filter | Yes |
| [`onestop_get_payment_service`](../services/one-stop/mcp/commerce.md#onestop_get_payment_service) | Read a visible payment service's native fixed-amount information | Yes |
| [`onestop_get_article_feedback`](../services/one-stop/mcp/knowledge.md#onestop_get_article_feedback) | Read native knowledge capabilities: ratings, helpfulness, comments, flags/reasons, subscription/inheritance, favourites and self-delivery channels | Yes |
| [`onestop_list_article_comments`](../services/one-stop/mcp/knowledge.md#onestop_list_article_comments) | Read visible knowledge comments/replies, author display names, text, dates, reactions, attachment IDs and delete permissions | Yes |
| [`onestop_get_request_activity`](../services/one-stop/mcp/requests.md#onestop_get_request_activity) | Read visible comments and attachment events on a verified own request/item, plus current reply/upload/state-action permissions | Yes |
| [`onestop_list_attachments`](../services/one-stop/mcp/attachments.md#onestop_list_attachments) | List attachments on a verified own request/item, a readable knowledge article/comment, or an active local draft | Yes |
| [`onestop_get_cart`](../services/one-stop/mcp/commerce.md#onestop_get_cart) | Read your native shopping cart, item quantities/prices, saved-cart IDs/names and checkout defaults | Yes |
| [`onestop_get_saved_cart`](../services/one-stop/mcp/commerce.md#onestop_get_saved_cart) | Inspect items in a verified own saved cart before loading it | Yes |
| [`onestop_list_favourites`](../services/one-stop/mcp/commerce.md#onestop_list_favourites) | Read your saved catalog favourites and which are pinned to the homepage | Yes |
| [`onestop_list_my_appointments`](../services/one-stop/mcp/appointments.md#onestop_list_my_appointments) | Read your native upcoming appointment list with appointment numbers, published dates/times and locations | Yes |
| [`onestop_get_appointment_configuration`](../services/one-stop/mcp/appointments.md#onestop_get_appointment_configuration) | Read the native appointment selector's configuration on a local catalog draft: enabled/mandatory flags, duration, booking horizon and weekdays | Yes |
| [`onestop_get_appointment_slots`](../services/one-stop/mcp/appointments.md#onestop_get_appointment_slots) | Read available appointment windows for one day using the draft's current native location/contact/reason configuration | Yes |
| [`onestop_prepare_request`](../services/one-stop/mcp/requests.md#onestop_prepare_request) | Prepare a native catalog form in a private in-memory browser tab | Yes |
| [`onestop_update_request_draft`](../services/one-stop/mcp/requests.md#onestop_update_request_draft) | Change editable questions on an in-memory draft and rerun native change scripts | Yes |
| [`onestop_discard_request_draft`](../services/one-stop/mcp/requests.md#onestop_discard_request_draft) | Close and discard a local draft | Yes |
| [`onestop_prepare_cart_checkout`](../services/one-stop/mcp/commerce.md#onestop_prepare_cart_checkout) | Create a 15-minute local checkout preview with the current own cart, delivery address and instructions | Yes |
| [`onestop_select_appointment_slot`](../services/one-stop/mcp/appointments.md#onestop_select_appointment_slot) | Select a slot from this draft's latest availability lookup using the native appointment event | Yes |
| [`onestop_submit_request`](../services/one-stop/mcp/requests.md#onestop_submit_request) | Execute a native action on a reviewed local draft: submit a real request, add it to your cart, or save it to favourites when that button is offered | Yes |
| [`onestop_update_profile`](../services/one-stop/mcp/account.md#onestop_update_profile) | Update one displayed editable own-profile field through its native inline editor | Yes |
| [`onestop_update_profile_picture`](../services/one-stop/mcp/account.md#onestop_update_profile_picture) | Upload the explicitly selected local image as your own ServiceNow profile picture using the native file input | Yes |
| [`onestop_set_notifications`](../services/one-stop/mcp/account.md#onestop_set_notifications) | Enable or disable your ServiceNow notification preference | Yes |
| [`onestop_set_user_preference`](../services/one-stop/mcp/account.md#onestop_set_user_preference) | Set an enabled own preference returned by get_profile | Yes |
| [`onestop_prepare_payment`](../services/one-stop/mcp/commerce.md#onestop_prepare_payment) | Ask One Stop to prepare a checkout link for a visible payment service | Yes |
| [`onestop_add_article_comment`](../services/one-stop/mcp/knowledge.md#onestop_add_article_comment) | Publish plain-text feedback to a knowledge article, or reply to a visible parent comment | Yes |
| [`onestop_delete_article_comment`](../services/one-stop/mcp/knowledge.md#onestop_delete_article_comment) | Delete a visible article comment only when the native menu permits deletion by the current user | Yes |
| [`onestop_set_article_comment_like`](../services/one-stop/mcp/knowledge.md#onestop_set_article_comment_like) | Like or unlike a visible knowledge comment using a desired state | Yes |
| [`onestop_rate_article`](../services/one-stop/mcp/knowledge.md#onestop_rate_article) | Submit a 1–5 star knowledge rating when the native control is enabled | Yes |
| [`onestop_set_article_helpful`](../services/one-stop/mcp/knowledge.md#onestop_set_article_helpful) | Submit helpful/not-helpful feedback only when the article offers that native control | Yes |
| [`onestop_flag_article`](../services/one-stop/mcp/knowledge.md#onestop_flag_article) | Flag a knowledge article with the user's explanation when the native flag control is available | Yes |
| [`onestop_set_article_subscription`](../services/one-stop/mcp/knowledge.md#onestop_set_article_subscription) | Subscribe/unsubscribe to article updates | Yes |
| [`onestop_set_article_favourite`](../services/one-stop/mcp/knowledge.md#onestop_set_article_favourite) | Set an article's native favourite state when its Favourite control is enabled | Yes |
| [`onestop_send_article_to_self`](../services/one-stop/mcp/knowledge.md#onestop_send_article_to_self) | Send this article to your registered email/SMS channel using the native Send to myself action | Yes |
| [`onestop_reply_to_request`](../services/one-stop/mcp/requests.md#onestop_reply_to_request) | Post a real additional comment to a verified own ticket/item when its current native state permits replying | Yes |
| [`onestop_take_request_action`](../services/one-stop/mcp/requests.md#onestop_take_request_action) | Execute a state action currently offered by the native own-ticket page | Yes |
| [`onestop_upload_attachment`](../services/one-stop/mcp/attachments.md#onestop_upload_attachment) | Upload an explicitly selected file from the configured One Stop upload directory to the verified target | Yes |
| [`onestop_download_attachment`](../services/one-stop/mcp/attachments.md#onestop_download_attachment) | Download a listed attachment of the verified target to a new explicit absolute file path, up to 20 MB | Yes |
| [`onestop_delete_attachment`](../services/one-stop/mcp/attachments.md#onestop_delete_attachment) | Delete an attachment only when it is listed on the verified target and native editing is allowed | Yes |
| [`onestop_rename_attachment`](../services/one-stop/mcp/attachments.md#onestop_rename_attachment) | Rename a listed editable attachment using the native attachment service | Yes |
| [`onestop_update_cart`](../services/one-stop/mcp/commerce.md#onestop_update_cart) | Change your native cart: set a permitted quantity, remove/clear items, append a saved cart, replace with a saved cart, or delete a saved cart | Yes |
| [`onestop_save_cart`](../services/one-stop/mcp/commerce.md#onestop_save_cart) | Save the current cart, or selected own cart item IDs, as a new named cart using native name/selection validation | Yes |
| [`onestop_submit_cart_checkout`](../services/one-stop/mcp/commerce.md#onestop_submit_cart_checkout) | Submit a reviewed cart checkout exactly once after checking account identity, expiry and unchanged cart contents | Yes |
| [`onestop_update_favourite`](../services/one-stop/mcp/commerce.md#onestop_update_favourite) | Pin/unpin/remove one own saved favourite or clear all favourites | Yes |
| [`onestop_set_catalog_favourite`](../services/one-stop/mcp/catalog.md#onestop_set_catalog_favourite) | Set a catalog item's favourite state through its category's native control | Yes |
| [`onestop_book_appointment`](../services/one-stop/mcp/appointments.md#onestop_book_appointment) | Book an appointment by optionally selecting a verified slot and submitting the reviewed native catalog draft once | Yes |

See the [One Stop @ SAC guide](../services/one-stop/mcp/index.md) for details, parameters, and limitations.
