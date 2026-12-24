# Ordivanta — Mathematical Optimisation Formulation

This document contains the formal Mixed-Integer Linear Programming (MILP) formulation, objective hierarchy, and independent validation principles used by Ordivanta.

---

## 1. Sets and Parameters

- $I$: Set of employees.
- $J$: Set of production units / workstations.
- $S$: Set of shift intervals.
- $d_{js}$: Required headcount demand for unit $j \in J$ in shift $s \in S$.
- $a_{is} \in \{0, 1\}$: Availability indicator ($1$ if employee $i$ is available for shift $s$, $0$ otherwise).
- $q_{ij} \in \{0, 1\}$: Qualification indicator under the configured policy:
  - **`ANY` (Disjunctive, default):**
    $$q_{ij} = \begin{cases} 1 & \text{if } S_j^{\text{unit}} = \emptyset \text{ or } (S_i^{\text{emp}} \cap S_j^{\text{unit}} \neq \emptyset) \\ 0 & \text{otherwise} \end{cases}$$
  - **`ALL` (Conjunctive):** $q_{ij} = 1$ iff $S_j^{\text{unit}} \subseteq S_i^{\text{emp}}$.
  - **`LEVEL_AND_CERTIFICATION` (Strict specialist):** $q_{ij} = 1$ iff skill proficiency levels and active certifications meet all unit requirements.
- $h_s$: Duration of shift $s$ in hours.
- $H_i$: Employee $i$'s maximum scheduled hours limit.
- $x_{ijs} \in \{0, 1\}$: Binary assignment variable ($1$ if employee $i$ works in unit $j$ on shift $s$).

---

## 2. Hard Constraints

### Coverage
- **Standard MILP (`recovery_mode = False`):**
  $$\sum_{i \in I} x_{ijs} \ge d_{js} \quad \forall j \in J, s \in S$$
- **Recovery MILP (`recovery_mode = True`):** Bounded shortage slack $u_{js}^{\text{short}} \ge 0$ is permitted and heavily penalized at Lexicographic Stage 1 so the solver maximizes feasible coverage instead of returning an unusable `INFEASIBLE` status during severe shocks:
  $$\sum_{i \in I} x_{ijs} + u_{js}^{\text{short}} \ge d_{js} \quad \forall j \in J, s \in S$$

### Availability & Qualifications
$$x_{ijs} \le a_{is}, \quad x_{ijs} \le q_{ij} \quad \forall i \in I, j \in J, s \in S$$

### Single Assignment per Shift
$$\sum_{j \in J} x_{ijs} \le 1 \quad \forall i \in I, s \in S$$

### Temporal Rest Intervals & Shift Non-Overlap
Let $\mathcal{C} = \{(s_1, s_2) : s_1 \ne s_2 \text{ and } (s_1, s_2) \text{ overlap or have rest gap } < T_{\text{min\_rest}}\}$:
$$\sum_{j \in J} x_{ijs_1} + \sum_{j \in J} x_{ijs_2} \le 1 \quad \forall i \in I, \forall (s_1, s_2) \in \mathcal{C}$$

### Maximum Scheduled Hours
$$L_i = \sum_{j \in J} \sum_{s \in S} h_s x_{ijs} \le H_i \quad \forall i \in I$$

---

## 3. Explicit Mathematical Objectives

When monetary hourly wage data is absent from the input schema, Ordivanta optimizes **non-monetary scheduled hours** and **workload fairness** rather than claiming unmodeled monetary cost savings:

1. **Total Scheduled Hours (Assignment Efficiency Proxy):**
   $$Z_{\text{hours}} = \sum_{i \in I} \sum_{j \in J} \sum_{s \in S} h_s x_{ijs}$$

2. **Workload Fairness ($L_1$-norm Sum of Absolute Deviations):**
   - **Uniform Target:** $\bar{H}_i = \frac{H_{\text{req}}}{|I|}$ when employee capacities are identical.
   - **Capacity-Aware Target:** $\bar{H}_i = H_{\text{req}} \cdot \frac{C_i}{\sum_{k \in I} C_k}$ where $C_i = e_i.\text{max\_hours}$.
   - **Linear Absolute Deviation Constraints:**
     $$u_i \ge L_i - \bar{H}_i, \quad u_i \ge \bar{H}_i - L_i \quad \forall i \in I$$
     $$Z_{\text{fairness}} = \sum_{i \in I} u_i$$

3. **Two-Stage Lexicographic Optimization (`two_stage=True`, default):**
   - **Stage 1 (Operational Efficiency):** Solve $\min Z_1 = Z_{\text{hours}} \to Z_1^*$.
   - **Stage 2 (Equity / Fairness):** Enforce $Z_{\text{hours}} \le Z_1^* \cdot (1 + \epsilon_{\text{tol}})$ (default $\epsilon_{\text{tol}} = 0.0$) and solve $\min Z_2 = Z_{\text{fairness}} + 0.0001 \cdot Z_{\text{hours}}$.
   - **Status Integrity:** `OPTIMAL` is reported **only** when both stages prove optimality. If Stage 1 times out with a feasible incumbent, Stage 2 optimizes fairness within the incumbent bound and returns `FEASIBLE`.

4. **Dynamic Disruption Recovery:**
   For same-day call-outs and demand surges, `recovery_milp_scheduler.py` additionally minimizes **schedule churn** (Hamming distance from the baseline roster $x_{ijs}^{\text{base}}$) lexicographically after coverage/criticality. See [`docs/RECOVERY_MILP_FORMULATION.md`](RECOVERY_MILP_FORMULATION.md) for full details.

---

## 4. Independent Post-Solve Validation

Solver variable outputs are never trusted directly as the final report. `backend/app/validation/schedule_validator.py` independently recomputes coverage, availability, qualification, duplicate shift assignments, temporal rest conflicts, and maximum hours directly from the original input scenario and extracted assignments, returning structured violations (`code`, `severity`, `entity_id`, `message`).
