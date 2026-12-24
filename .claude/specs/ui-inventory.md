# UI inventory

Everything in the website today, and where it goes in the redesign.
**Approved.** Every suggestion under "Questions" at the end is accepted. The app
name (Q2) is still to be chosen.

## Across the whole site

| Today | New design |
| --- | --- |
| Browser tab title "Documents" | Kept (app name: Q2) |
| Full-page "Loading…" while the saved sign-in is read | Centred, muted |
| Light **and dark** theme, following the system setting | Kept, with a new "Dark mode" switch in the sidebar and on the sign-in pages (added on request; dark colours are not in the spec) |
| System font | Schibsted Grotesk |
| No icons, logo or custom menus | None added, except the menu button under 900px and a close button on the source panel |
| Unknown addresses redirect to sign-in or the main page | Unchanged |
| Focus ring | 2px green |

## Sign in (`/sign-in`) and create account (`/sign-up`)

| Today | New design |
| --- | --- |
| No app name on these pages | App name at the top left (Q2) |
| Card centred on the page | Left column, 360px, left-aligned; no card |
| Title "Welcome back" / "Create your account" | 28px: "Sign in" / "Create account" (Q3) |
| Line "Sign in to see your documents." / "Sign up to start uploading documents." | Under the title, muted |
| Field "Email", placeholder "you@example.com", required | Label above |
| Field "Password", required | Label above |
| Button "Sign in" / "Sign up" | Green: "Sign in" / "Create account" |
| Button while sending: "Please wait…", disabled | Same |
| Error (Supabase's message, or "Could not reach the server. Try again.") | Red, above the button. Supabase does not say which field, so none go under a field |
| Notice "Check your email to confirm your account, then sign in." | Green text above the button |
| Browser's own checks for empty or invalid fields | Unchanged |
| "No account? **Sign up**" / "Have an account? **Sign in**" | Under the form: "New here? Create account" / "Have an account? Sign in" |
| Nothing | **New:** the still "Example" on the right, hidden on small screens |

## Main page (`/`): header and sessions

| Today | New design |
| --- | --- |
| Top bar heading "Documents" | App name at the top of the sidebar (Q2) |
| User's email (shortened if long) | Bottom of the sidebar |
| Button "Sign out" | Bottom of the sidebar, under the email |
| Error if signing out fails | Above the "Sign out" button |
| Label "Session" and a dropdown of sessions | Sidebar list headed "Sessions"; selected one in green with a green line |
| Button "New session" (disabled while busy) | Top of the sidebar |
| Button "Rename" (browser prompt "New name for this session") | Under the selected session (Q4) |
| Button "Delete" (browser confirm: files and chat history are removed for good) | Under the selected session, red, "Delete session" (Q4) |
| "Loading sessions…" | In the sidebar list |
| "Could not load your sessions: …", "Could not create a session: …", "Could not rename the session: …", "Could not delete the session: …", "A session name can be up to 100 characters." | In the sidebar, under the list |
| Tabs "Documents" and "Chat" | Sidebar links under the sessions; same switching, no new routes |

## Documents

| Today | New design |
| --- | --- |
| No page title | 20px title "Documents" |
| Large drop area, click to choose, "Drop files here, or click to choose" | Low dashed bar, "Drop files here, or choose files"; green while dragging |
| "PDF, DOCX, TXT or MD, up to 20 MB each" | "PDF, Word, TXT or Markdown, up to 20 MB each" |
| No separate upload button | "Upload files" button beside the title (Q5) |
| Upload lines: file name + "waiting", "uploading", "done", "failed" | Lines under the bar: "Waiting", "Uploading…", "Done", "Failed", each with a dot |
| Reason under a failed upload (e.g. "The file is empty", or the server's message) | Red, under the name. Wording unchanged |
| Upload lines stay until the page is reloaded, also after changing session | Unchanged |
| Table column "Name" | Same; long names wrap |
| Column "Status": "uploaded", "processing", "ready", "failed" | Dot and word: "Waiting", "Processing", "Ready", "Failed" |
| Under status: "13 chunks" when ready | Muted, under the status |
| Under status: error when failed | Red, under the status |
| Column "Uploaded": full date and time | Column "Added": "Today, 4:10 pm", "Yesterday", or the date (Q6) |
| Unnamed actions column | Same |
| Button "Download" | Kept (Q7) |
| Button "Process again" (ready and failed only; disabled while busy) | Kept (Q7) |
| Button "Delete" (browser confirm; disabled while busy) | Kept, red, "Delete document" for screen readers and in the menu if Q7 allows one |
| "Loading documents…" | Muted, in place of the table |
| "No documents in this session yet." | "No documents in this session. Upload one to start asking questions." |
| "Could not load documents: …", "Could not refresh documents: …", "Could not delete/process/download "name": …" | Red, above the table |
| Table refreshes every 5 seconds while something is waiting | Unchanged |

## Chat

| Today | New design |
| --- | --- |
| No page title | 20px title "Chat" |
| Button "Load older" | Above the oldest message |
| Question in a coloured bubble on the right | Kept as a green bubble on the right (changed on request; the spec says no bubbles) |
| Answer in a card | Grey bubble on the left (changed on request), 32px between exchanges |
| "[1]" buttons (named "Source 1") | Highlight-coloured number buttons |
| Clicking opens the passage under the answer; clicking again closes it | 380px panel on the right, with a close button and Escape (under 900px it covers the page) |
| Source heading: number, file name, section heading, page(s) | Top of the panel |
| Source text (scrolls if long) | Body of the panel, highlighted |
| No list of sources under an answer | "Sources" list under each answer (Q8) |
| "This answer was not saved." | Red, under the answer |
| "No questions yet." | "Ask a question about the documents in this session." |
| "Loading history…" | Same, muted |
| "Could not load the history: …" with button "Try again" | Red, at the top |
| "Thinking…" | "Searching your documents..." where the answer will appear |
| "No document in this session is ready to be searched yet." | Same message, with a link to Documents (Q9) |
| Error after asking (limit reached, AI busy, and so on); the question stays in the box | Red, above the box |
| Question box: 2 lines, resizable by hand, 1,000 character limit, read-only while waiting, placeholder "Ask about the documents in this session", screen-reader label "Your question" | Stays at the bottom; grows up to 6 lines; placeholder "Ask about your documents" |
| Enter sends, Shift+Enter adds a line | Unchanged |
| Button "Ask" (disabled when empty or waiting) | "Send" |
| "n of 30 questions used today" | Muted, under the box |
| Scrolls to the newest message | Unchanged |
| Late answers never appear in another session; switching pages keeps a pending answer | Unchanged |

## Questions

| # | Question | Suggestion |
| --- | --- | --- |
| 1 | A dark theme exists today, but the spec gives only light colours. | Light only, as the colour list says. The alternative needs a dark value for every colour. |
| 2 | What is the app name? Today it only says "Documents", which would repeat the page name. | You choose one. |
| 3 | May the titles "Welcome back" and "Create your account" become "Sign in" and "Create account"? | Yes, the sketch shows "Sign in". |
| 4 | Where do Rename and Delete go? The sketch does not show them. | Two small text buttons under the selected session. |
| 5 | The sketch has an "Upload files" button, which does not exist. Add it? | Yes: it opens the same file chooser as the drop area. |
| 6 | May the date format change to "Today, 4:10 pm"? | Yes. |
| 7 | The sketch shows a "..." menu per row. There is none today. | Keep the three visible buttons, styled as quiet text. |
| 8 | The sketch lists "Sources" under each answer, which does not exist today. Add it? | Yes: it opens the same panel. |
| 9 | "No ready documents" should link to Documents. The link is new. | Yes. |
