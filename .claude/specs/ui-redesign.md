# Spec: UI redesign

## Goal

Give the RAG chat website a clean, modern look on four pages: sign in, create
account, documents and chat.

Change only how it looks. Every element and feature that exists today stays.

## Step 1: Study the current design first

Do this before changing any code.

1. Read every page and component in the frontend.
2. Write `.claude/specs/ui-inventory.md`, listing for each page: every button,
   link, field, label, icon, menu, table column, message, loading state, empty
   state and error.
3. For each one, note where it will go in the new design.
4. Show me the list and **wait for my approval**.

If something in the current design is not mentioned in this spec, keep it and
style it to match. If this spec mentions something that does not exist today,
do not add it, except the example on the sign-in pages. When unsure, ask.

## Do not change

- API calls, Supabase code, sign-in logic, routes, validation or `backend/`
- What any button does
- The styling method already used (Tailwind, CSS modules or plain CSS)

Do not add a component library. The only new package is
`@fontsource-variable/schibsted-grotesk`.

## Design idea

The app answers from the user's own documents and shows where each answer came
from. So the one special element is the **source marker**: a number in the
answer that looks like yellow highlighter on paper. Clicking it opens the
passage beside the answer, with the same yellow. Everything else stays quiet.

## Colours

Define these once as variables and use nothing else.

| Name         | Value     | Use                                           |
| ------------ | --------- | --------------------------------------------- |
| Page         | `#FFFFFF` | Main background                               |
| Panel        | `#F1F4F3` | Sidebar, upload area, hover                   |
| Ink          | `#1D2A2E` | Text                                          |
| Muted        | `#566469` | Secondary text                                |
| Line         | `#D5DCDA` | Dividers                                      |
| Field border | `#7D8B90` | Borders of inputs                             |
| Green        | `#0B5C4D` | Main button, links, selected item, focus ring |
| Highlight    | `#FFE27A` | Source markers and the open passage **only**  |
| Red          | `#B3261E` | Errors, delete                                |
| Amber        | `#8A5300` | Waiting and processing                        |

Light theme only, unless a dark theme exists today.

## Type and shape

- Font: Schibsted Grotesk everywhere, with `sans-serif` as fallback
- Sizes: 14 for details, 16 for text and fields, 20 for page titles, 28 for the
  sign-in title. Weights: 400 and 600.
- Answers: 16px, line height 1.6, at most 70 characters wide
- Spacing in steps of 4px: 4, 8, 12, 16, 24, 32, 48
- Corners: 6px on buttons, fields and menus. Panels and tables are square.
- Shadows only on menus and dialogs. Separate areas with lines and spacing.

## Avoid the "AI-generated" look

- No purple or blue gradients, glowing effects, glass or blurred shapes
- No sparkle, robot, brain or magic-wand icons, and no emoji
- No rows of identical rounded cards
- No chat bubbles or avatars
- No all-caps labels, and no small label above every title
- No fade-in or slide-up effects when a page loads
- No marketing phrases such as "Unlock the power of your documents"

## Pages

### Sign in and create account

```
+---------------------------+-----------------------------+
|  App name                 |                             |
|                           |  How many sick days do      |
|  Sign in                  |  I get?                     |
|  Email    [___________]   |                             |
|  Password [___________]   |  You get 10 sick days per   |
|  [ Sign in ]              |  year [1].                  |
|                           |                             |
|  New here? Create account |  1  handbook.pdf, page 12   |
+---------------------------+-----------------------------+
```

- Left: the form, 360px wide, text aligned left, labels above the fields
- Right: a still example on the Panel colour that shows what the app does,
  labelled "Example". Hidden on small screens.
- Both pages share the same layout
- Errors appear under the field they belong to, or above the button

### Layout after sign-in

```
+--------------+------------------------------------------+
| App name     |                                          |
| New session  |                                          |
|              |              page content                |
| Sessions     |                                          |
|  HR policies |                                          |
|  Semester 5  |                                          |
|              |                                          |
| Documents    |                                          |
| Chat         |                                          |
| Email, Sign  |                                          |
| out          |                                          |
+--------------+------------------------------------------+
```

- Sidebar 240px wide on the Panel colour
- The selected session and page have green text and a 3px green line on the left

### Documents

```
Documents                                   [Upload files]
+--------------------------------------------------------+
| Drop files here, or choose files                       |
| PDF, Word, TXT or Markdown, up to 20 MB each           |
+--------------------------------------------------------+
notes.pdf        Uploading...
photo.png        This file type isn't supported

Name               Status        Added
handbook.pdf       Ready         Today, 4:10 pm   ...
syllabus.docx      Processing    Today, 4:12 pm   ...
old-scan.pdf       Failed        Yesterday        ...
                   No text found in this file
```

- The upload area is a low bar with a dashed line. It turns green while files
  are dragged over it.
- The document list is a table with lines between rows, not cards
- Status is a word with a small dot: Ready green, Waiting and Processing amber,
  Failed red. Show the reason under a failed file.
- No documents yet: "No documents in this session. Upload one to start asking
  questions."

### Chat

```
|  How many sick days do I get?         | handbook.pdf    x |
|                                       | Leave policy,     |
|  You get 10 sick days per year [1].   | page 12           |
|  Unused days don't carry over [2].    |                   |
|                                       | Employees receive |
|  Sources                              | 10 sick days in   |
|  1  handbook.pdf, page 12             | each year...      |
|  2  handbook.pdf, page 13             |                   |
|                                       |                   |
|  [ Ask about your documents     Send ]|                   |
```

- Questions in weight 600, answers below in normal text, both aligned left, with
  32px between exchanges
- Source markers use the Highlight colour and are real buttons
- Clicking a marker or a source opens the passage in a 380px panel on the right.
  Escape or the close button closes it.
- The question box stays at the bottom, grows up to 6 lines and has a visible
  Send button. Enter sends, Shift+Enter adds a line.
- While waiting: "Searching your documents..." in Muted where the answer will
  appear
- No messages yet: "Ask a question about the documents in this session."
- No ready documents: say so, and link to the Documents page

## Wording

- Normal sentence case, short and clear
- Buttons say what they do: "Upload files", "Delete document", "Create account"
- Errors say what happened and what to do next

## Small screens and accessibility

- Must work from 360px wide with no sideways scrolling
- Under 900px: the sidebar opens from a menu button, and the source panel covers
  the page
- Under 600px: each table row becomes two lines, name then status and date
- Everything works by keyboard, with a 2px green focus ring
- Every field has a label, and every icon button has a name for screen readers
- Never show status by colour alone

## Done when

- [ ] Every item in `ui-inventory.md` is present and still works
- [ ] All four pages match this spec at 360, 768 and 1440px wide
- [ ] Loading, empty and error states are styled on every page
- [ ] A long file name, a long answer and 50 documents do not break the layout
- [ ] No colours or fonts outside this spec remain in the code
- [ ] Existing tests and the frontend build pass

## Build order

Stop after each step and show me the result.

1. Inventory, then wait for approval
2. Colours, font, buttons and fields
3. Sign in and create account
4. Sidebar and layout
5. Documents
6. Chat and source panel
7. Small screens, then check everything against the inventory
