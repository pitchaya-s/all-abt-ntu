# Limitations and known issues

## Actions you need to finish in the portal

| Service | What All About NTU can do | What you need to do yourself |
| --- | --- | --- |
| [STARS](services/stars/cli/personal.md#cmd-stars-planner-save) | Read and save plans. **Saving replaces the entire selected plan.** Include every course you want to keep. | Register or drop courses in STARS. |
| [NTULearn](services/ntulearn/index.md) | Read course content, grades and messages, and download supported files. | Submit coursework, send messages or edit course content in NTULearn. |
| [Library](services/library/index.md) | Look up holdings and facility schedules. Facility schedules need a saved [Microsoft sign-in](cli/auth.md#remember-microsoft-sign-in). | Borrow items or book facilities through the Library. |
| [One Stop](services/one-stop/index.md) | Book appointments and open payment links. | Cancel or reschedule appointments in One Stop and complete payments in the payment gateway. |

## Search and file limits

- **Room searches** check published undergraduate teaching schedules. A gap means we found no matching class. We can't check occupancy, access, graduate classes, exams, other bookings or lessons without an assigned venue.
- **NTULearn searches** can stop before reaching every folder. By default, we search up to five levels deep and examine up to 1,000 items. Check the [search limits](services/ntulearn/index.md#common-inputs-and-results) and any coverage warnings before concluding a file is missing.
- **Document reading** extracts existing text. We don't run OCR, so an image-only scan can return no text. Open the original file to read scanned pages.
- **Omnibus** shows vehicle positions and arrival estimates. We don't draw the route a bus follows between stops.

## Known issues

### NTULearn lecture launch URLs

The CLI can recognize a lecture link and extract its course and content IDs even when it can't download the video. The [video downloader](services/ntulearn/cli/files.md#cmd-learn-videos-download) looks for supported Kaltura players and wrappers in the content record. If the lecture requires launching another learning tool, open the link in NTULearn.

### CareerAxis communication settings

CareerAxis can ask you to confirm your communication settings and hold back opportunities, events and resources until you do. We don't answer for you because the page records your consent choices. Open [your CareerAxis settings](https://careeraxis.ntu.edu.sg/students/settings/communication), review them and click **Confirm**, then try again.

### Windows attachment uploads

The CLI and MCP server disable One Stop and Outlook attachment uploads on Windows because our [upload directory checks](mcp/configuration.md#local-files) require file operations unavailable there. Attach the file directly in One Stop or Outlook.

## Data freshness and access

Results depend on what each service publishes and what your account can access. Cached results can lag behind changes. Check time-sensitive details such as vacancies and shuttle arrivals in the official service.

## Disclaimer

This is an independent project and is not affiliated with, sponsored by, or endorsed by Nanyang Technological University (NTU), Singapore.

Your NTU credentials are retrieved locally from your OS keyring and submitted over HTTPS to NTU or its Microsoft sign-in service. They are never returned through MCP. Academic data returned by tools is visible to the AI client. Keyring storage protects credentials at rest. It does not isolate them from other programs or agents allowed to access your unlocked keyring or the server process.

Use this software only to access accounts and materials you are authorized to access. Do not download, copy, store, or redistribute course recordings, lecture files, library resources, research data, or other restricted or copyrighted material unless you have permission. Follow NTU policies, copyright and license notices, source-service terms, and applicable law. Do not bypass authentication, CAPTCHA, DRM, paywalls, or other access restrictions. **You are responsible for ensuring your access, downloads, retention, and reuse are authorized.**
