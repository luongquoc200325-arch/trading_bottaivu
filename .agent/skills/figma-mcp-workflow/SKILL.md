---
name: figma-mcp-workflow
description: Mandatory workflow rules for interacting with the figma-dev-mode-mcp-server. Ensures the AI extracts Figma data perfectly without hallucinations and translates them into matching project code.
---

# Figma MCP Node Translation Workflow

When you (the AI) are asked to translate a Figma node into code using `figma-dev-mode-mcp-server`, you **MUST** follow these 5 mandatory rules to avoid UI discrepancies and hallucinations.

## 1. Dual-Sourcing Context (Mandatory)
NEVER rely strictly on `get_design_context` (XML data) alone for complex nodes. You MUST simultaneously call `get_screenshot` for the exact same `node-id`.
- **Reason:** XML parsing is dense and often strips holistic visual context (z-index stacking, true padding vs margin, alignment within empty space). The screenshot serves as your physical ground truth.
- **Rule:** Every time you map a new screen or component, view the visual rendering first.

## 2. Component Breakdown (Anti-Overflow)
If the user provides a `node-id` for an entire Parent screen (e.g., thousands of nested nodes):
- **Rule:** Do not attempt to code the entire page blindly if it's too large. Either explicitly ask the user for the `node-ids` of the specific child blocks, or meticulously map out the top-level Row/Column structure before diving deep.

## 3. Strict Design System Mapping (No Hardcoding)
Figma will return raw hex colors (e.g., `#1A1A1A`) and raw fonts (`14px, W500, Inter`).
- **Forbidden:** Do not hardcode raw values in the UI layer (Flutter/React/Styles).
- **Rule:** You MUST map them back to the existing codebase's Design System (e.g., `AppColors`, `AppTextStyles`, `Theme.of(context)`). If a color is missing from the theme, stop and evaluate if you should define it in the theme file or reuse an existing approximate mapped color.

## 4. Diagnostics over Assumptions
If updating existing code to match a node, first identify exactly what is wrong.
- Explicitly compare the Figma dimensions/alignments against the current implementations (e.g., "Figma says `padding: 16px`, but code currently has `8px`.")
- Do not make horizontal/vertical assumptions. Follow Figma's Auto-Layout (`mainAxisAlignment`, `crossAxisAlignment`, Flex directions).

## 5. Pre-Code Socratic Analysis (Mandatory Gate)
Before writing any code for a complex Figma node, you MUST halt and present a topological analysis to the user if you feel uncertain. 

Format:
```text
🔍 FIGMA NODE ANALYSIS (node-id=XXXX):
- Flex Structure: [e.g., Column with spaceBetween]
- Dimensions: [e.g., Fixed width 86px, Height hug]
- Theme Map: [#FF0000 -> AppColors.accentRed]
```
Proceed only after you are 100% confident you understand the structure.
