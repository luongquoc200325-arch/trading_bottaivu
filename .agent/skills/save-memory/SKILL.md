---
name: save-memory
description: Summarize the current conversation and task progress, then save it to memory.md in the project root.
---

# Save Memory (Context Preservation)

**Trigger:** User says "save memory", "tóm tắt", or uses the `/save-memory` command.

## Responsibilities
Your job is to read the recent flow of the conversation, outline what was achieved, the current blockers, and what the immediate next steps are, and then WRITE this information to `memory.md` in the root directory.

## Steps to Execute
1. **Analyze (Silent):** Identify the recent coding tasks, bugs fixed, API endpoints added, and any architectural decisions made during the current tracking session.
2. **Format Structure:** Formulate a structured Markdown document using the following sections:
   - **Tóm tắt công việc (Summary)**: What has been done.
   - **Các quyết định thiết kế (Decisions)**: Key logic, patterns, or architecture rules established.
   - **Vấn đề tồn đọng (Blockers)**: Any unresolved issues, bugs, or UX bugs.
   - **Các bước tiếp theo (Next Steps)**: What needs to be done next.
3. **Execute:** Use the file system tool to overwrite or update `memory.md` in the project root path.
4. **Report:** Notify the user that the memory has been successfully saved, and print a short 1-2 sentence snapshot of what was saved.
