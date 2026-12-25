# Product Requirements

## Problem
LCs handled by voice can go wrong: the wrong feeder is cleared, or a permit is returned while someone is still on the line.

## Users
Lineman (requests and returns), crew (confirm clear), operator (approves, watches status).

## Goal
No LC moves forward on an unclear or mismatched statement.

## Requirements
| ID | Requirement | Status |
| --- | --- | --- |
| R1 | Request by Telugu-English voice | Done |
| R2 | Matching feeder and pole read-back | Done |
| R3 | Operator approval | Done |
| R4 | Return held until all crew confirm | Done |
| R5 | Active LC cannot be cancelled by voice | Done |
| R6 | Timestamped audit log | Done |
| R7 | Permits survive a restart | Done |
| R8 | Each crew member confirms from own phone | Partly: own PIN login |

## Non-goals
Equipment control, SCADA, replacing official apps or procedure, real utility data.
