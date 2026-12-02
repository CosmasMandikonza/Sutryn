# SUTRYN — IBM AI Builders Challenge Submission Checklist

**Deadline audit (checked December 2, 2026 on `https://aibuilderschallenge-na.bemyapp.com/`):**
- **Public event page:** December 10, 2026 at 5:00 PM EST.
- **Linked official rules PDF (About section):** Previously specified December 2, 2026 at 5:00 PM EST (footer links a second PDF).
- **Action:** Treat **December 2, 2026 at 5:00 PM EST** as conservative until written organizer clarification confirms December 10.

---

## Submission Deliverables Checklist

| # | Requirement | Status | Owner | Artifact / Action Needed |
| --- | --- | --- | --- | --- |
| 1 | **IBM SkillsBuild Certificates** (*"How IBM Bob and AI Tools Are Changing the Way Solutions Are Built"*, ~15 min) for **every** team member | **HUMAN REQUIRED** | Founder & Team | Complete course at `skills.yourlearning.ibm.com/activity/ALM-COURSE_4076311` and upload PDF certificates for all teammates to BeMyApp. |
| 2 | **BeMyApp Project Entry Published** (challenge selection, problem, AI approach, Bob usage, team roles) | **HUMAN REQUIRED** | Founder | Copy verified text from `docs/submission/PRODUCT_DESCRIPTION.md` and `docs/submission/IBM_BOB_EVIDENCE.md`; publish on BeMyApp portal. |
| 3 | **Presentation Slides** | **READY IN REPO** | Generated + Founder review | `docs/submission/SUTRYN_IBM_Pitch_Deck.pptx` (8 slides in Surgical Radiography theme with real verified screenshots). Review and upload PDF/PPTX to BeMyApp. |
| 4 | **≤ 3-Minute Narrated Demo Video** (spoken voice-over showing real working app) | **HUMAN RECORDING REQUIRED** | Founder | Record screen + voice-over following `docs/submission/DEMO_SCRIPT_AND_STORYBOARD.md` and `docs/submission/DEMO_RUNBOOK.md` (optional: add `GEMINI_API_KEY` first for live AI observations). Upload to YouTube/Vimeo/BeMyApp. |
| 5 | **Working Prototype / Repository Link** | **READY LOCALLY (PRs #19–#23 open)** | Founder | Merge PR stack (`#19 → #20 → #21 → #22 → #23`) onto `main` after review. **Do NOT deploy unauthenticated backend publicly with sensitive or patient data**; keep simulation-only boundary explicit. |
| 6 | **IBM Bob Primary-Tool Verification** | **HUMAN CHECK REQUIRED** | Founder | Confirm with organizers that IBM Bob foundational build + Z.ai continuation after trial-credit expiry satisfies rules; preserve honest attribution in `docs/submission/IBM_BOB_EVIDENCE.md`. |
| 7 | **Media Licensing Check** | **VERIFIED & SAFE** | Completed | Pending-review Royal Society binary is untracked from Git (`.gitignore`); all checked-in `test_data/` fixtures are original synthetic FFmpeg training media. |

*Note: This checklist is a preparation status tracker — the entry has **NOT** been submitted on the BeMyApp platform yet.*
