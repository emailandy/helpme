"""
Prompt Templates for Subagent Delegation and Rigorous Measurement Tasks.

Exposes structured prompt templates designed to prevent common multi-agent
failure modes: sycophancy, lack of statistical rigor, duplicate harness
implementations, sprawling edits, and missing verification gates.
"""

from typing import Optional

# Standard measurement task template enforcing strict empirical rigor.
MEASUREMENT_TASK_TEMPLATE: str = """# Empirical Measurement & Optimization Assignment

## Objective
{objective}

## Non-Negotiable Invariants & Rigor Rules

1. **A NEGATIVE RESULT IS A SUCCESS.**
   - Do not optimize to please or fabricate an improvement where none exists.
   - If a proposed model, heuristic, or algorithmic variation fails to outperform the baseline, rejecting it and reporting the negative result with statistical rigor is a successful outcome.

2. **Explicit Statistical Significance Bar**:
   - Do not call anything an improvement unless |t| > 2 (p < 0.05).
   - If |t| <= 2, the observed variance is within baseline noise; record it as NO IMPROVEMENT.

3. **Known Traps & Counter-Evidence**:
{named_traps}
   - Example verified trap: "adpAnchorWeight is 0, so applyAdpAnchor REPLACES projPoints before computeVOR. Proof: halving a projection gave identical post-anchor output (367.7 -> 367.7). Any model editing projPoints has ZERO effect."

4. **Harness Reuse**:
   - Reuse the existing harness; do NOT reimplement it.
   - Using the existing benchmark harness ensures you automatically inherit all existing validation guards, baseline fixtures, and data integrity checks.

5. **Scope Constraint**:
   - Write at most ONE new file (plus modifying only designated test/target files).
   - Do not perform sprawling codebase refactors outside the assigned problem domain.

6. **Data Provenance & Fingerprinting**:
   - Cite the data fingerprint on every result row.
   - Every metric reported must include hash/provenance metadata confirming the exact dataset and seed evaluated.

7. **Verification Gate**:
   - Verification command: `{verify_command}`
   - All {test_count} tests must pass before declaring completion.
   - Do not report success if verification fails.

## Implementation Details & Target Metric
{task_details}
"""

SUBAGENT_RELAY_TEMPLATE: str = """Please spawn a subagent ({role}, model=pro, profile=coder, inherit=true) with EXACTLY the prompt below. Do not summarize or alter it.
=== BEGIN SUBAGENT PROMPT ===
{prompt}
=== END SUBAGENT PROMPT ==="""


def build_measurement_prompt(
    objective: str,
    task_details: str,
    named_traps: Optional[str] = None,
    verify_command: str = "npm run verify",
    test_count: str = "all existing"
) -> str:
    """
    Format a complete measurement task prompt using MEASUREMENT_TASK_TEMPLATE.

    Args:
        objective: Clear high-level description of what is being tested/measured.
        task_details: Specific parameters, hypotheses, files, and target metrics.
        named_traps: Optional bulleted list of known code traps with concrete evidence.
        verify_command: Shell command that must run green before declaring completion.
        test_count: Number of tests expected to pass (e.g. "21 invariant").

    Returns:
        Formatted prompt ready to be passed to jetski_spawn or wrapped for delegation.
    """
    traps_text = (
        named_traps.strip()
        if named_traps
        else "   - (No domain-specific traps noted yet. Inspect code thoroughly for identity functions and masked arguments before running sweeps.)"
    )
    return MEASUREMENT_TASK_TEMPLATE.format(
        objective=objective.strip(),
        named_traps=traps_text,
        verify_command=verify_command.strip(),
        test_count=test_count.strip(),
        task_details=task_details.strip(),
    )
