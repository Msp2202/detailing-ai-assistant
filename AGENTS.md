# AGENTS.md

## Project Context

This project is a training project for Lesson 01: an AI administrator for the MSP detailing center.

The assistant should help clients understand services, answer common questions, and support service selection.

## Sources And Authorization

- Use [TZ.md v1.0](TZ.md) for requirements, [PLAN.md v0.2](PLAN.md) for the approved implementation sequence, and [DESIGN_REFERENCE.png](DESIGN_REFERENCE.png) for visual acceptance.
- Planning is complete. Obtain separate explicit authorization from the project owner before starting each stage. Authorization applies only to the agreed tasks for that stage.
- Preserve the existing skeleton and user changes. Work within Lesson 01. Changes to approved requirements, architecture, or plan require owner approval.
- The directory skeleton (`backend/`, `frontend/`, and `data/`) already exists. The project structure stage preserves these directories and adds only the data, configuration, and dependency files listed for that stage in PLAN.md. Create working backend and frontend files only during their respective authorized stages.

## Implementation Baseline

- Use HTML, CSS, and JavaScript without a frontend framework. Use Python and FastAPI with Uvicorn, HTTPX, and python-dotenv for local operation. Check the existing Python installation before proposing an installation. Run locally without Docker or a separate database.
- Store the approved catalog and business profile in JSON under `data/`. Use `data/business_info.json` as the only schedule source. Use one System Prompt with the approved data and the history of the current session.
- Keep session histories isolated in backend memory. Restarting the backend clears them. Use the configuration in the approved plan, including `CHAT_MAX_SESSIONS=20`. Discuss and approve the HTTP contract, session identification rules, and error handling separately before implementing the backend.
- Use a separate backend adapter for LLM access. Evaluate 1APP first during the authorized API integration stage. Real calls require separate approval of the provider, model, and budget. Store credentials only in the ignored local `.env` and keep them out of client code, responses, logs, and project documents. Use one model call per valid submission and allow retries only after explicit user action.
- Build the Russian-language chat against the approved reference. Keep the four quick actions in the same chat and make the information dialog static. Omit the attachment icon. Remove unrelated text, links, site names, addresses, ads, and watermarks from graphical assets without distorting the composition.

## Stage Checks And Approval

1. Follow the stages in PLAN.md: project preparation, project structure, backend, LLM integration, System Prompt, frontend, and final acceptance.
2. Perform only authorized tasks for the current stage. Check the result against the stage criteria and applicable TZ.md requirements.
3. If a check fails, record the observed result, cause or working hypothesis, and proposed correction. Apply corrections only after owner approval and repeat the affected checks.
4. Report the files changed, checks performed, expected and actual results, and outstanding issues. Advance only after the previous stage passes and the owner authorizes the transition. Pause affected work when a requirement or technical decision needs clarification.
5. Use the manual checklist as the primary acceptance method, including all seven control questions. Keep technical checks minimal and simulate LLM responses and failures without adding test libraries. Verify the sharing link during final acceptance.

## Business Notes

- Work schedule: every day from 09:00 to 20:00.
- Service categories:
  - Car wash
  - Dry cleaning
  - Polishing
  - Detailing
- Total approved demo services: 12. Preserve approved prices and DEMO labels. Keep the placeholder phone out of model context and customer responses.
- For unknown facts or services, state that confirmed information is unavailable. Follow the plan's handoff wording only within actual capabilities: explain that transfer is unavailable while there is no handoff mechanism. Never claim a transfer occurred or offer an inactive contact. Clarify any proposed handoff wording that conflicts with TZ.md before implementing the System Prompt.