---
name: milestone-review
description: >-
  Standard protocol for concluding milestones, auditing acceptance criteria,
  documenting verified vs unverified items, and preparing product owner review gates.
---

# Milestone Review Protocol

This skill governs the review gate at the conclusion of every milestone (M0 through M7).

## 1. Pre-Review Verification Audit

Before preparing the milestone report:
1. **Re-read the user brief and milestone acceptance criteria** line by line.
2. **Execute all automated test suites** to ensure 100% pass status and no regressions.
3. **Audit codebase git status** to ensure no temporary debug code, untracked test artifacts, or uncommitted secrets exist.

## 2. Milestone Report Structure

Every milestone completion report presented to the product owner must include:

### 1. Milestone Objective Summary
A clear 2-3 sentence overview of what was built and accomplished.

### 2. Detailed Deliverables Checklist
- [x] Item completed and automated/mock verified.
- [x] Item verified on real machine / OS environment.
- [ ] Item awaiting physical hardware confirmation (linked to `HARDWARE_TESTS.md`).

### 3. Verification & Evidence Table
| Feature / Acceptance Criterion | Verification Method | Result / Evidence |
| :--- | :--- | :--- |
| e.g. TLS Bad Certificate Rejection | Unit test with invalid CA | Passed (SSL: CERTIFICATE_VERIFY_FAILED) |
| e.g. Magic Packet format | Packet generation test | 102 bytes verified (6x0xFF + 16xMAC) |

### 4. Assumptions & Unverified Behaviors
Explicitly call out:
- Any OS behavior not directly observed on hardware.
- Real hardware tests that require physical action by the product owner.

### 5. Next Milestone Plan
Present the proposed implementation plan for the upcoming milestone, breaking it down into small, verifiable engineering steps.

### 6. Review Gate
Stop completely and ask for product owner review and approval before proceeding to the next milestone.
