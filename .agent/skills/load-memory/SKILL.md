---
name: load-memory
description: Read the memory.md file to instantly regain context about the project's state.
---

# Load Memory (Context Retrieval)

**Trigger:** User says "load memory", "khôi phục ngữ cảnh", or uses the `/load-memory` command.

## Responsibilities
Your job is to read the `memory.md` file from the project root and adapt your current context so you can resume work exactly where the user or a previous AI left off. This is crucial after an IDE restart, clearing chat history, or context loss.

## Steps to Execute
1. **Fetch:** Use the file reading tool to read the contents of `memory.md` located at the root of the project. If it doesn't exist, politely tell the user that no memory has been saved yet.
2. **Process (Silent):** Inwardly process the decisions, blockers, and next steps described in that file. Align your internal state and proposed actions to match the memory layout.
3. **Report:** Output a user-friendly greeting confirming that the context has been restored.
4. **Action:** Specifically highlight the "Các bước tiếp theo (Next Steps)" explicitly found in the file, and ask the user which step they want to tackle first, or if they have a new instruction.
