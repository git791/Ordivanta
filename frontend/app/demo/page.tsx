'use client';

import { useState, useEffect, useCallback } from 'react';
import PageHeader from '@/components/ui/PageHeader';
import StatusBadge from '@/components/ui/StatusBadge';
import KpiCard from '@/components/ui/KpiCard';
import { api } from '@/lib/api';
import type {
  QualificationPolicy,
  ScenarioResponse,
  SolveResponse,
} from '@/lib/types';
import { addNotification } from '@/lib/notifications';
import { setWorkerAbsence } from '@/lib/workerSync';
import {
  SparklesIcon,
  ArrowPathIcon,
  UserGroupIcon,
  UserMinusIcon,
  BoltIcon,
  ExclamationTriangleIcon,
} from '@heroicons/react/24/outline';

interface BenchmarkInfo {
  id: string;
  datasetId: string;
  defaultInstanceId: string;
  name: string;
  provenance: string;
  source: string;
  checksum: string;
  notes: string;
  supportsRestHours: boolean;
}

const BENCHMARKS: BenchmarkInfo[] = [
  {
    id: 'synthetic_mfg',
    datasetId: 'synthetic_manufacturing',
    defaultInstanceId: 'mfg_standard_sample',
    name: 'Primary Synthetic Manufacturing Facility',
    provenance: 'Ordivanta Synthetic Manufacturing Benchmark',
    source: 'backend/app/sample_data.py',
    checksum: 'Deterministic domain scenario (mfg_standard_sample)',
    notes: 'Models production work cells, skills, availability windows, and maximum hours.',
    supportsRestHours: true,
  },
  {
    id: 'matsp',
    datasetId: 'shift_scheduling',
    defaultInstanceId: '1',
    name: 'Multi-Activity Tour Scheduling (MATSP)',
    provenance: 'Côté, Gendreau, & Rousseau (2011), INFORMS Journal on Computing',
    source: 'https://www.schedulingbenchmarks.org/matsp/',
    checksum: '64d2572a11b8dd820fa4bc88a5360fbc3532cf2b',
    notes: 'Macro-level workforce shift roster planning mapped from benchmark instances.',
    supportsRestHours: false,
  },
  {
    id: 'smptsp',
    datasetId: 'smptsp',
    defaultInstanceId: 'Instance_1',
    name: 'Shift Minimisation Personnel Task Scheduling (SMPTSP)',
    provenance: 'Smet, Wauters, Mihaylov, & Vanden Berghe (2014), Journal of Heuristics',
    source: 'https://github.com/psmet1/smptsp/tree/main/instances',
    checksum: 'da895a04fbe7d5bb0da938e5352c80c25a07530c',
    notes: 'Skill-constrained workstation task allocation & shift minimisation.',
    supportsRestHours: false,
  },
  {
    id: 'ptsp',
    datasetId: 'ptsp',
    defaultInstanceId: 'ptsp_1',
    name: 'Personnel Task Scheduling Problem (PTSP)',
    provenance: 'Krishnamoorthy, Ernst, & Baatar (2012), Annals of Operations Research',
    source: 'https://andreas-ernst.github.io/Mathprog-ORlib/info/readmePTSP.html',
    checksum: '3a342416f406bd23bb0d740ebc77d9c0e0b3c6bb',
    notes: 'Personnel task assignments with qualification matrices.',
    supportsRestHours: false,
  },
  {
    id: 'instances1_24',
    datasetId: 'nurse_rostering',
    defaultInstanceId: 'Instance1',
    name: 'Nurse Rostering Benchmark (INRC-I)',
    provenance: 'Curtois & Qu (2014), International Nurse Rostering Competition',
    source: 'https://www.schedulingbenchmarks.org/nrp/',
    checksum: 'f982418dfd05e44e3738656d2da18e751bf9b7741d36d299dd394d79c275af64',
    notes: 'Preserved unchanged in data/instances1_24; mapped transparently.',
    supportsRestHours: false,
  },
];

type AlgorithmChoice = 'recovery_milp' | 'standard_milp' | 'greedy';

export default function RealismDemoPage() {
  const [selectedBenchmark, setSelectedBenchmark] = useState<string>(BENCHMARKS[0].id);
  const [scenario, setScenario] = useState<ScenarioResponse | null>(null);
  const [loadingScenario, setLoadingScenario] = useState<boolean>(false);
  const [scenarioError, setScenarioError] = useState<string | null>(null);

  const [disruptionMode, setDisruptionMode] = useState<'single_worker' | 'facility_rate'>('single_worker');
  const [selectedAbsentWorkerId, setSelectedAbsentWorkerId] = useState<string>('');
  const [absenteeism, setAbsenteeism] = useState<number>(10);
  const [demandSurge, setDemandSurge] = useState<number>(20);
  const [voluntaryOt, setVoluntaryOt] = useState<boolean>(true);
  const [qualPolicy, setQualPolicy] = useState<QualificationPolicy>('ANY');
  const [algorithm, setAlgorithm] = useState<AlgorithmChoice>('recovery_milp');

  const [isSolving, setIsSolving] = useState<boolean>(false);
  const [solveError, setSolveError] = useState<string | null>(null);
  const [solveResult, setSolveResult] = useState<SolveResponse | null>(null);
  const [runCount, setRunCount] = useState<number>(0);
  const [lastRunTime, setLastRunTime] = useState<string | null>(null);
  const [appliedToLive, setAppliedToLive] = useState<boolean>(false);

  const activeBench = BENCHMARKS.find((b) => b.id === selectedBenchmark) || BENCHMARKS[0];

  const loadBenchmarkScenario = useCallback(async (bench: BenchmarkInfo) => {
    setLoadingScenario(true);
    setScenarioError(null);
    setSolveResult(null);
    setSolveError(null);
    setAppliedToLive(false);

    try {
      let targetScenarioId: string | null = null;
      try {
        const instances = await api.getDatasetInstances(bench.datasetId);
        const preferred =
          instances.find((inst) => inst.instance_id === bench.defaultInstanceId) ||
          instances[0];
        if (preferred) {
          const loaded = await api.loadDatasetInstance(bench.datasetId, preferred.instance_id);
          setScenario(loaded.scenario);
          if (loaded.scenario.employees.length > 0) {
            setSelectedAbsentWorkerId(loaded.scenario.employees[0].id);
          } else {
            setSelectedAbsentWorkerId('');
          }
          return;
        }
      } catch {
        // Fallback to existing scenarios or sample scenario if dataset files are not present
        const existing = await api.getScenarios();
        if (existing.length > 0) {
          targetScenarioId = existing[0].id;
        } else {
          const sample = await api.loadSample();
          targetScenarioId = sample.id;
        }
      }

      if (!targetScenarioId) {
        throw new Error('No scenario could be loaded from the backend.');
      }

      const fullScenario = await api.getScenario(targetScenarioId);
      setScenario(fullScenario);
      if (fullScenario.employees.length > 0) {
        setSelectedAbsentWorkerId(fullScenario.employees[0].id);
      } else {
        setSelectedAbsentWorkerId('');
      }
    } catch (err: unknown) {
      const msg =
        err && typeof err === 'object' && 'errors' in err
          ? JSON.stringify((err as { errors: unknown }).errors)
          : err instanceof Error
          ? err.message
          : 'Failed to load scenario from backend API.';
      setScenarioError(msg);
      setScenario(null);
    } finally {
      setLoadingScenario(false);
    }
  }, []);

  useEffect(() => {
    const t = setTimeout(() => {
      void loadBenchmarkScenario(activeBench);
    }, 0);
    return () => clearTimeout(t);
  }, [activeBench, loadBenchmarkScenario]);

  const runLiveSolve = async () => {
    if (!scenario) {
      setSolveError('Load a valid scenario from the backend before solving.');
      return;
    }

    setIsSolving(true);
    setSolveError(null);
    setAppliedToLive(false);

    try {
      const response = await api.solve({
        scenario_id: scenario.id,
        algorithm: algorithm === 'greedy' ? 'greedy' : 'milp',
        objective: {
          primary: 'feasibility',
          include_assignment_cost: false,
          fairness_weight: 0,
          two_stage: true,
          two_stage_tolerance: 0,
          min_rest_hours: activeBench.supportsRestHours ? 11.0 : 0.0,
          qualification_policy: qualPolicy,
          recovery_mode: algorithm === 'recovery_milp',
        },
        time_limit_seconds: 60,
        absent_employee_ids:
          disruptionMode === 'single_worker' && selectedAbsentWorkerId
            ? [selectedAbsentWorkerId]
            : undefined,
        absenteeism_rate:
          disruptionMode === 'facility_rate' ? absenteeism / 100 : undefined,
        demand_multiplier:
          disruptionMode === 'facility_rate' ? 1 + demandSurge / 100 : undefined,
        overtime_enabled: voluntaryOt,
      });

      setSolveResult(response);
      setRunCount((prev) => prev + 1);
      setLastRunTime(new Date().toLocaleTimeString());

      addNotification({
        title: `${algorithm === 'recovery_milp' ? 'Recovery MILP' : algorithm === 'standard_milp' ? 'Standard MILP' : 'Greedy'} Solved (${response.status})`,
        message: `Run ${response.run_id}: ${response.metrics.coverage_rate.toFixed(1)}% coverage in ${response.runtime_seconds.toFixed(3)}s.`,
        type: 'recovery',
        severity:
          response.status === 'OPTIMAL' || response.status === 'FEASIBLE'
            ? 'success'
            : 'warning',
        actionUrl: `/schedule/${response.run_id}`,
        actionLabel: 'Inspect Full Roster',
      });
    } catch (err: unknown) {
      const msg =
        err && typeof err === 'object' && 'errors' in err
          ? JSON.stringify((err as { errors: unknown }).errors)
          : err instanceof Error
          ? err.message
          : 'Solver request failed.';
      setSolveError(msg);
    } finally {
      setIsSolving(false);
    }
  };

  const handleApplyToLiveSystem = () => {
    if (!selectedAbsentWorkerId || !scenario) return;
    const emp = scenario.employees.find((e) => e.id === selectedAbsentWorkerId);
    const name = emp?.name ?? selectedAbsentWorkerId;
    setWorkerAbsence(selectedAbsentWorkerId, true, 'Unplanned Call-Out (Synced from Recovery)');
    addNotification({
      title: `${name} Absence Synchronized`,
      message: `${name} flagged absent in local portal state after live recovery run ${solveResult?.run_id ?? ''}.`,
      type: 'absence',
      severity: 'warning',
      actionUrl: '/dashboard',
      actionLabel: 'Open Dashboard',
    });
    setAppliedToLive(true);
  };

  const selectedEmployee = scenario?.employees.find((e) => e.id === selectedAbsentWorkerId);

  const employeeNameMap = new Map(
    (scenario?.employees ?? []).map((e) => [e.id, e.name])
  );
  const shiftNameMap = new Map(
    (scenario?.shifts ?? []).map((s) => [s.id, s.name])
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Live Workforce Recovery & Benchmark Evaluation"
        description="Execute real PuLP/HiGHS MILP, Lexicographic Recovery MILP, or Greedy solves against persisted scenarios."
      />

      <div className="grid grid-cols-1 lg:grid-cols-[1fr_360px] gap-6">
        <div className="flex flex-col gap-5">
          {/* Benchmark Provenance Card */}
          <div className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-5">
            <h2 className="text-base font-semibold text-[var(--ink)] mb-3">
              1. Benchmark Dataset &amp; Provenance
            </h2>
            <div className="flex flex-wrap gap-2.5 mb-4">
              {BENCHMARKS.map((b) => (
                <button
                  key={b.id}
                  type="button"
                  onClick={() => setSelectedBenchmark(b.id)}
                  className={`px-3.5 py-2 rounded-lg text-xs font-medium cursor-pointer border transition-colors ${
                    selectedBenchmark === b.id
                      ? 'border-[var(--primary)] bg-[var(--primary-soft)] text-[var(--primary)]'
                      : 'border-[var(--border)] bg-transparent text-[var(--ink-muted)] hover:bg-slate-50'
                  }`}
                >
                  {b.name}
                </button>
              ))}
            </div>

            <div className="bg-[var(--canvas)] border border-[var(--border)] rounded-lg p-3.5 text-xs">
              <div className="grid grid-cols-[140px_1fr] gap-y-2">
                <span className="text-[var(--ink-muted)] font-medium">Origin:</span>
                <span className="text-[var(--ink)]">{activeBench.provenance}</span>
                <span className="text-[var(--ink-muted)] font-medium">Canonical URL:</span>
                <span className="text-[var(--ink)] font-mono break-all">{activeBench.source}</span>
                <span className="text-[var(--ink-muted)] font-medium">SHA-256 Checksum:</span>
                <span className="text-[var(--ink)] font-mono">{activeBench.checksum}</span>
                <span className="text-[var(--ink-muted)] font-medium">Loaded Scenario:</span>
                <span className="text-[var(--ink)]">
                  {loadingScenario
                    ? 'Loading scenario from backend...'
                    : scenario
                    ? `${scenario.name} (${scenario.employees.length} employees, ${scenario.units.length} units, ${scenario.shifts.length} shifts)`
                    : 'Not loaded'}
                </span>
              </div>
            </div>

            {scenarioError && (
              <div className="mt-3 p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-start gap-2">
                <ExclamationTriangleIcon className="w-4 h-4 shrink-0 mt-0.5" />
                <div>
                  <strong>Backend Scenario Load Failed:</strong> {scenarioError}
                </div>
              </div>
            )}
          </div>

          {solveError && (
            <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-start gap-2">
              <ExclamationTriangleIcon className="w-4 h-4 shrink-0 mt-0.5" />
              <div>
                <strong>Solver Error:</strong> {solveError}
              </div>
            </div>
          )}

          {/* Live Solver Results View */}
          {solveResult && (
            <div className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-5">
              <div className="flex flex-wrap justify-between items-center gap-3 mb-4">
                <div>
                  <h2 className="text-base font-semibold text-[var(--ink)] m-0">
                    Solver Output &amp; Independent Validation
                  </h2>
                  <p className="text-xs text-[var(--ink-muted)] mt-1">
                    Run #{runCount} (<span className="font-mono">{solveResult.run_id}</span>) solved in{' '}
                    <span className="font-mono font-semibold text-slate-800">
                      {solveResult.runtime_seconds.toFixed(3)}s
                    </span>{' '}
                    at {lastRunTime}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-xs px-2.5 py-1 rounded-full bg-slate-100 font-mono text-slate-700">
                    Algorithm: <strong>{solveResult.algorithm.toUpperCase()}</strong>
                  </span>
                  <StatusBadge status={solveResult.status} />
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-5">
                <KpiCard
                  label="Coverage Rate"
                  value={`${solveResult.metrics.coverage_rate.toFixed(1)}%`}
                  note={`${solveResult.metrics.total_filled_positions} / ${solveResult.metrics.total_required_positions} positions`}
                />
                <KpiCard
                  label="Unfilled Positions"
                  value={`${solveResult.metrics.unfilled_positions} pos`}
                  note={solveResult.metrics.unfilled_positions === 0 ? 'Full demand met' : 'Shortage remaining'}
                />
                <KpiCard
                  label="Workload Spread"
                  value={
                    solveResult.metrics.workload_spread !== null
                      ? `${solveResult.metrics.workload_spread.toFixed(1)} h`
                      : 'N/A'
                  }
                  note="Max minus min hours"
                />
                <KpiCard
                  label="Hard Violations"
                  value={`${solveResult.metrics.hard_constraint_violations}`}
                  note="Independent validator"
                />
              </div>

              {/* Plain-Language Shortage & Bottleneck Explanations */}
              {(solveResult.explanations && solveResult.explanations.length > 0) && (
                <div className="bg-amber-50/70 border border-amber-200 rounded-lg p-4 mb-4">
                  <h3 className="text-sm font-semibold text-amber-950 mb-2">
                    Why Positions Could Not Be Staffed
                  </h3>
                  <ul className="m-0 pl-5 text-xs space-y-1.5 text-amber-900">
                    {solveResult.explanations.map((exp, idx) => (
                      <li key={`exp-${idx}`}>{exp}</li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Warnings & Violations from Backend */}
              {(solveResult.warnings.length > 0 || solveResult.violations.length > 0) && (
                <div className="bg-[var(--canvas)] border border-[var(--border)] rounded-lg p-4 mb-4">
                  <h3 className="text-sm font-semibold text-[var(--ink)] mb-2">
                    Solver &amp; Validator Diagnostics
                  </h3>
                  <ul className="m-0 pl-5 text-xs space-y-1.5">
                    {solveResult.warnings.map((w, idx) => (
                      <li key={`w-${idx}`} className="text-[var(--ink)]">
                        {w}
                      </li>
                    ))}
                    {solveResult.violations.map((v, idx) => (
                      <li key={`v-${idx}`} className="text-rose-700">
                        <strong>[{v.code}]</strong> {v.message}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Real Unit Shift Breakdown */}
              {scenario && (
                <div className="border border-slate-200 rounded-xl overflow-hidden text-xs">
                  <div className="bg-slate-100/80 px-4 py-2.5 font-bold text-slate-800 flex items-center justify-between">
                    <span>Workstation Shift Assignments ({scenario.units.length} Units)</span>
                    <span className="font-mono text-[11px] font-normal text-slate-500">
                      Total assignments: {solveResult.assignments.length}
                    </span>
                  </div>
                  <div className="divide-y divide-slate-100">
                    {scenario.units.map((unit) => {
                      const unitAssignments = solveResult.assignments.filter(
                        (a) => a.unit_id === unit.id
                      );
                      return (
                        <div
                          key={unit.id}
                          className="p-3 bg-white flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                        >
                          <div>
                            <strong className="text-slate-900 block">{unit.name}</strong>
                            <span className="text-slate-500 text-[11px]">
                              Required skills:{' '}
                              {unit.required_skills.length > 0
                                ? unit.required_skills.join(', ')
                                : 'None'}
                            </span>
                          </div>
                          <div className="flex flex-wrap gap-1.5 justify-end">
                            {unitAssignments.length === 0 ? (
                              <span className="text-rose-700 font-semibold bg-rose-50 px-2 py-0.5 rounded-md">
                                No assignments
                              </span>
                            ) : (
                              unitAssignments.map((a, i) => (
                                <span
                                  key={`${a.employee_id}-${a.shift_id}-${i}`}
                                  className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 font-medium"
                                >
                                  {employeeNameMap.get(a.employee_id) ?? a.employee_id} (
                                  {shiftNameMap.get(a.shift_id) ?? a.shift_id})
                                </span>
                              ))
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Sync action */}
              {disruptionMode === 'single_worker' && selectedEmployee && (
                <div className="mt-4 p-4 bg-purple-50/80 border border-purple-200/90 rounded-xl flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <h4 className="text-xs font-bold text-purple-950 flex items-center gap-1.5">
                      <SparklesIcon className="w-4 h-4 text-purple-700" />
                      <span>Synchronize Absence to Local Portal State</span>
                    </h4>
                    <p className="text-xs text-purple-800 mt-0.5">
                      Flags {selectedEmployee.name} absent in local browser state for dashboard preview.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={handleApplyToLiveSystem}
                    disabled={appliedToLive}
                    className={`px-4 py-2 rounded-full text-xs font-bold transition-all shrink-0 cursor-pointer ${
                      appliedToLive
                        ? 'bg-emerald-600 text-white cursor-default'
                        : 'bg-purple-700 hover:bg-purple-800 text-white'
                    }`}
                  >
                    {appliedToLive ? '✓ Synchronized' : 'Sync Absence to Portal'}
                  </button>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Configuration Controls Sidebar */}
        <div className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-5 h-fit">
          <h2 className="text-sm font-semibold text-[var(--ink)] mb-4">
            Operational Shock &amp; Policy Controls
          </h2>

          <div className="flex flex-col gap-4">
            <div>
              <label className="block text-xs font-semibold text-[var(--ink)] mb-1.5">
                Disruption Scenario Type
              </label>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <button
                  type="button"
                  onClick={() => setDisruptionMode('single_worker')}
                  className={`p-2 rounded-lg font-semibold border text-left cursor-pointer transition-all ${
                    disruptionMode === 'single_worker'
                      ? 'border-purple-600 bg-purple-50 text-purple-900 ring-1 ring-purple-600'
                      : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-center gap-1.5 mb-0.5">
                    <UserMinusIcon className="w-3.5 h-3.5 text-rose-600" />
                    <span>Single Call-Out</span>
                  </div>
                  <span className="text-[10px] text-slate-500 font-normal block truncate">
                    {selectedEmployee?.name ?? 'Select employee'}
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => setDisruptionMode('facility_rate')}
                  className={`p-2 rounded-lg font-semibold border text-left cursor-pointer transition-all ${
                    disruptionMode === 'facility_rate'
                      ? 'border-purple-600 bg-purple-50 text-purple-900 ring-1 ring-purple-600'
                      : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-center gap-1.5 mb-0.5">
                    <UserGroupIcon className="w-3.5 h-3.5 text-indigo-600" />
                    <span>Facility Shock %</span>
                  </div>
                  <span className="text-[10px] text-slate-500 font-normal block">
                    Macro Absenteeism Rate
                  </span>
                </button>
              </div>
            </div>

            {disruptionMode === 'single_worker' ? (
              <div className="p-3 bg-rose-50/70 border border-rose-200/90 rounded-xl text-xs space-y-2">
                <div className="flex items-center justify-between font-bold text-rose-900">
                  <span>Targeted Absent Worker:</span>
                  <span className="text-[10px] bg-rose-100 text-rose-800 px-2 py-0.5 rounded-full font-bold">
                    Absent
                  </span>
                </div>
                <div>
                  <label className="text-[11px] font-semibold text-slate-600 block mb-1">
                    Select Absent Employee:
                  </label>
                  <select
                    value={selectedAbsentWorkerId}
                    onChange={(e) => {
                      setSelectedAbsentWorkerId(e.target.value);
                      setAppliedToLive(false);
                    }}
                    disabled={!scenario || scenario.employees.length === 0}
                    className="w-full bg-white border border-rose-200 rounded-lg p-2 text-xs font-semibold text-slate-900 outline-none cursor-pointer"
                  >
                    {(scenario?.employees ?? []).map((emp) => (
                      <option key={emp.id} value={emp.id}>
                        {emp.name} ({emp.skills.join(', ')})
                      </option>
                    ))}
                  </select>
                </div>
                {selectedEmployee && (
                  <div className="pt-1 text-[11px] text-slate-600 border-t border-rose-200/60">
                    <strong className="text-slate-800 block">
                      {selectedEmployee.name} ({selectedEmployee.id})
                    </strong>
                    <div>Skills: {selectedEmployee.skills.join(', ') || 'None'}</div>
                    <div>Max Hours: {selectedEmployee.max_hours}h</div>
                  </div>
                )}
              </div>
            ) : (
              <>
                <div>
                  <div className="flex justify-between text-xs mb-1.5">
                    <label className="font-medium text-[var(--ink)]">Absenteeism Rate</label>
                    <span className="text-[var(--primary)] font-semibold">{absenteeism}%</span>
                  </div>
                  <input
                    type="range"
                    min="0"
                    max="30"
                    step="5"
                    value={absenteeism}
                    onChange={(e) => setAbsenteeism(Number(e.target.value))}
                    className="w-full accent-[var(--primary)]"
                  />
                </div>

                <div>
                  <div className="flex justify-between text-xs mb-1.5">
                    <label className="font-medium text-[var(--ink)]">Demand Surge</label>
                    <span className="text-[var(--primary)] font-semibold">+{demandSurge}%</span>
                  </div>
                  <input
                    type="range"
                    min="0"
                    max="50"
                    step="10"
                    value={demandSurge}
                    onChange={(e) => setDemandSurge(Number(e.target.value))}
                    className="w-full accent-[var(--primary)]"
                  />
                </div>
              </>
            )}

            <div>
              <label className="block text-xs font-medium text-[var(--ink)] mb-1.5">
                Qualification Policy
              </label>
              <select
                value={qualPolicy}
                onChange={(e) => setQualPolicy(e.target.value as QualificationPolicy)}
                className="w-full p-2 rounded-lg border border-[var(--border)] bg-[var(--canvas)] text-[var(--ink)] text-xs"
              >
                <option value="ANY">ANY (Disjunctive match)</option>
                <option value="ALL">ALL (All required skills)</option>
                <option value="LEVEL_AND_CERTIFICATION">LEVEL &amp; CERT (Strict specialist)</option>
              </select>
            </div>

            <div className="flex items-center justify-between">
              <div>
                <span className="text-xs font-medium text-[var(--ink)]">Voluntary Overtime</span>
                <p className="text-[11px] text-[var(--ink-muted)] m-0">Respects opt-in consent</p>
              </div>
              <input
                type="checkbox"
                checked={voluntaryOt}
                onChange={(e) => setVoluntaryOt(e.target.checked)}
                className="w-4 h-4 accent-[var(--primary)]"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-[var(--ink)] mb-1.5">
                Optimization Method
              </label>
              <select
                value={algorithm}
                onChange={(e) => setAlgorithm(e.target.value as AlgorithmChoice)}
                className="w-full p-2 rounded-lg border border-[var(--border)] bg-[var(--canvas)] text-[var(--ink)] text-xs"
              >
                <option value="recovery_milp">Lexicographic Recovery MILP</option>
                <option value="standard_milp">Standard Baseline MILP</option>
                <option value="greedy">Greedy Baseline</option>
              </select>
            </div>

            <button
              type="button"
              disabled={isSolving || loadingScenario || !scenario}
              onClick={runLiveSolve}
              className={`w-full py-3 px-4 rounded-xl font-bold text-sm text-white shadow-md transition-all flex items-center justify-center gap-2 cursor-pointer ${
                isSolving || loadingScenario || !scenario
                  ? 'bg-purple-400 cursor-not-allowed'
                  : 'bg-purple-700 hover:bg-purple-800 active:scale-[0.99]'
              }`}
            >
              {isSolving ? (
                <>
                  <ArrowPathIcon className="w-4 h-4 animate-spin" />
                  <span>Solving via Backend API...</span>
                </>
              ) : (
                <>
                  <BoltIcon className="w-4 h-4" />
                  <span>
                    {solveResult ? `Re-Run Schedule Recovery (#${runCount + 1})` : 'Run Schedule Recovery'}
                  </span>
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
