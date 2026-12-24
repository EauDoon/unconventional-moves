# Machine-readable plans

Use the bundled [v0.1 schema](moves.schema.json) for prose-based JSON plans or [v0.2 schema](moves-v0.2.schema.json) for measurable experiment cards. Keep their existing fields; place framing in `goal`, causal reasoning in `why_overlooked`, and the final recommendation in `prioritized_action`. Both require five to seven moves and `sources`; use an empty array when no sources are needed. JSON object field order has no meaning.

Version 0.2 also requires `selected_move_id` and numeric experiment bounds for every move. Name that same move ID as the first choice in `prioritized_action`; a selection does not establish human approval. Keep `start_within_hours` at 0 to 48 and `duration_hours` at 1 to 48. Test a narrower hypothesis if longer proof is needed. Use only supplied or measured baselines; do not invent numbers or call missing measurements assumptions to force v0.2. When meaningful inputs are missing, use v0.1 and explain what needs measuring. Clearly fictional, explicitly requested numeric examples may use labeled synthetic values.

The optional offline CLI provides structural checks and tracking, not evidence verification or permission. Before a trial, establish actual consent, realistic bounds, and rollback. Stop conditions override numeric success. Observations do not prove causation, hashes do not authenticate their truth, and meeting a target never authorizes continuation or expansion.

Never pad a plan to five moves or emit JSON that only looks valid. If the goal is unsafe or fewer than five moves are feasible, explain that in prose instead.
