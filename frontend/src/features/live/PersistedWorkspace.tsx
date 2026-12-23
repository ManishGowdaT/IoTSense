import {lazy,Suspense} from 'react';
const RoomCharts=lazy(()=>import('./RoomCharts').then(m=>({default:m.RoomCharts})));
import './board.css';
import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {Activity,Building2,Gauge,History,Bell,HardDrive,Settings} from 'lucide-react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ApiError, requestJson } from '../../shared/api/http';
import { appConfig } from '../../shared/config/env';
import { provisionalHygiene, comparisonIndex, collectReference, stableReference, type ReferencePoint } from './provisionalHygiene';

type User = { id: string; email: string; display_name: string; role: string; organization_id: string | null; status: string };
type Reading = { sensor_key: string; metric: string; value: number | null; unit: string; quality: string; metadata: Record<string, unknown> };
type CauseFinding = { kind: string; key: string; label: string; source: string; quality: string; observed_at?: string; interpretation?: string; evidence_ids?: string[] };
type ExternalContext = CauseFinding & { value: number; unit: string; scope: string };
type Room = {
  washroom_id: string; name: string; location_label: string | null;
  facility: { id: string; name: string };
  devices: Array<{ id: string; name: string; status: string; last_seen_at: string | null; firmware_version: string | null; sensors: Array<{ sensor_key: string; status: string; model: string }> }>;
  latest: null | { event_id: string; device_id: string | null; sequence: number; observed_at: string; received_at: string; source_mode: string; firmware_version: string; readings: Reading[] };
  cause_indicators?: { local_indicators: CauseFinding[]; data_quality: CauseFinding[]; external_context: ExternalContext[] };
  hygiene_score: null | { value: number | null; classification: string; algorithm_version: string; quality: string; source_mode: string; calculated_at: string; explanation: string[] };
};
type Snapshot = { items: Room[]; generated_at: string };
type Dashboard = {
  generated_at: string; source_state: string; washroom_count: number; active_alert_count: number;
  washrooms: Array<{ id: string; name: string; facility_name: string; status: string;
    score: { value: number | null; classification: string; quality: string; algorithm_version: string; source_mode: string; calculated_at: string; explanation: string[] } | null;
    last_telemetry_at: string | null; active_alert_count: number; device_online: boolean; device_reporting: boolean; device_status: string }>;
};
type HistoricalReading = Reading & { event_id: string; sequence: number; source_mode: string; firmware_version: string; observed_at: string; received_at: string };
type Incident = { id: string; washroom_id: string; title: string; severity: string; status: string; opened_at: string; source_mode: string; evidence_summary: string };
type Task = { started_at?:string|null; completed_at?:string|null; id: string; washroom_id: string; title: string; status: string; assignee_id: string | null; incident_id: string | null; created_at: string; events?: Array<{ id: string; event_type: string; occurred_at: string; note: string | null }> };
type CleaningRecovery = { definition: string; eri: { confirmed_cleanings: number; with_observed_recovery: number; recovery_coverage_percent: number | null; median_recovery_seconds: number | null }; items: Array<{ id: string; task_id: string; washroom_id: string; verifier_id: string; outcome: string; confirmed_at: string; recovery_seconds: number | null; sensor_response_trend?: { status: string; reason: string; pre_sample_count: number; post_sample_count: number; pre_median: number | null; post_median: number | null; interpretation: string } }> };
type ResearchInspection = { id: string; washroom_id: string; inspected_at: string; protocol_version: string; condition_label: string; blinding_status: string; note: string | null };
type HistoryMeta = { total: number; accepted_telemetry_events: number; events_with_observations: number; events_without_observations: number; event_observation_coverage_percent: number | null; denominators: Array<{ source_mode: string; quality: string; record_count: number }> };
type Staff = { id: string; display_name: string; role: string; status: string };
type AnalyticsReport = {
  from: string; to: string; interval: string; timezone: string; total: number; has_more: boolean; page: number;
  summary: { incidents_opened: number; incidents_resolved: number; cleaning_tasks_completed: number; devices_with_telemetry: number; devices_in_scope: number; device_reporting_coverage_percent: number | null; average_incident_response_seconds: number | null; average_cleaning_task_seconds: number | null; observation_records: number; observation_denominators: Array<{ source_mode: string; quality: string; record_count: number }>; accepted_telemetry_events: number; events_with_observations: number; events_without_observations: number; event_observation_coverage_percent: number | null };
  points: Array<{ observed_at: string; washroom_id: string; metric: string; value: number | null; unit: string; quality: string; source_mode: string; sample_count: number }>;
};
type InAppNotification = { id: string; incident_id: string | null; title: string; body: string; created_at: string; read_at: string | null };
type NotificationPreferences = { channels: Array<'in_app'>; event_preferences: Record<string, boolean>; quiet_hours: { enabled: boolean; start: string; end: string; timezone: string }; delivery_note: string };

const persistedPages = [
  { id: 'dashboard', label: 'Dashboard', path: '/app/dashboard', icon: Gauge, description: 'Hygiene score and current washroom measurements.' },
  { id: 'washrooms', label: 'Washrooms', path: '/app/washrooms', icon: Building2, description: 'Facility coverage and washroom reporting status.' },
  { id: 'washroom-detail', label: 'Washroom detail', path: '/app/washrooms/north-wing-washroom-1', icon: Building2, description: 'Current condition, sensor response, and recent measurements.' },
  { id: 'sensors', label: 'Sensor detail', path: '/app/sensors/mq135-sample', icon: Activity, description: 'Sensor quality, electrical detail, and environmental context.' },
  { id: 'history', label: 'Reading history', path: '/app/reading-history', icon: History, description: 'Persisted sensor observations for the selected washroom.' },
  { id: 'analytics', label: 'Analytics', path: '/app/analytics', icon: Gauge, description: 'Stored telemetry and operational summaries.' },
  { id: 'operations', label: 'Alerts & cleaning', path: '/app/alerts', icon: Bell, description: 'Evidence, incidents, and cleaning tasks.' },
  { id: 'devices', label: 'Devices', path: '/app/devices', icon: HardDrive, description: 'Registered device state and measurement diagnostics.' },
  { id: 'settings', label: 'Settings', path: '/app/settings', icon: Settings, description: 'Workspace notification preferences and signed-in account.' },
] as const;

function csrfToken() {
  return document.cookie.split('; ').find((item) => item.startsWith('iotsense_csrf='))?.split('=').slice(1).join('=') ?? '';
}

function displayValue(reading: Reading) {
  const { value } = reading;
  if (value === null) return 'Unavailable';
  if (reading.metric === 'pressure_pa') return `${Number((value / 100).toFixed(2))} hPa`;
  if (reading.metric === 'gas_resistance_ohm') return `${Number((value / 1000).toFixed(3))} kΩ`;
  const formatted = Number.isInteger(value) ? String(value) : String(Number(value.toFixed(3)));
  const unit = reading.unit === 'Cel' ? '°C' : reading.unit === '1' ? '' : reading.unit;
  return `${formatted}${unit === '%' ? ' %' : unit ? ` ${unit}` : ''}`;
}

function readingName(reading: Reading) {
  const names: Record<string, string> = {
    analog_raw: reading.sensor_key === 'mq135' ? 'MQ-135 · raw ADC' : reading.sensor_key === 'mq3' ? 'MQ-3 · raw ADC' : `${reading.sensor_key} · raw ADC`,
    temperature_c: 'BME680 · temperature', relative_humidity_pct: 'BME680 · humidity',
    pressure_pa: 'BME680 · pressure', gas_resistance_ohm: 'BME680 · gas resistance', relative_index: `${reading.sensor_key} · relative index`,
  };
  return names[reading.metric] ?? `${reading.sensor_key} · ${reading.metric.replaceAll('_', ' ')}`;
}

function sourceLabel(reading: Reading) {
  if (reading.metadata.integration_replay === true) return 'Recorded sensor capture - integration replay';
  if (reading.quality === 'missing') return 'No value received';
  if (reading.quality === 'uncalibrated') return 'Physical sensor · uncalibrated raw reading';
  if (reading.quality === 'valid') return 'Physical sensor · validated format';
  return `Physical sensor · ${reading.quality.replaceAll('_', ' ')}`;
}

function metadataNumber(reading: Reading | undefined, key: string) {
  const value = reading?.metadata[key];
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function buildTrendSeries(rows: HistoricalReading[], sensorKey: 'mq135' | 'mq3', start: number, end: number) {
  const observations = rows.filter((row) => row.sensor_key === sensorKey && row.metric === 'relative_index')
    .filter((row) => Number.isFinite(Date.parse(row.observed_at)))
    .sort((left, right) => Date.parse(left.observed_at) - Date.parse(right.observed_at));
  const points = observations.filter((row) => row.value !== null && Number.isFinite(row.value)
    && row.value >= 0 && row.value <= 100 && ['valid', 'uncalibrated'].includes(row.quality));
  const position = (row: HistoricalReading) => ({
    x: 12 + (end === start ? 0.5 : (Date.parse(row.observed_at) - start) / (end - start)) * 696,
    y: 168 - (row.value as number) / 100 * 144,
  });
  const segments: string[] = [];
  let current: HistoricalReading[] = [];
  let previousAt: number | null = null;
  const flush = () => { if (current.length > 1) segments.push(current.map((row) => { const point = position(row); return `${point.x},${point.y}`; }).join(' ')); current = []; };
  for (const row of observations) {
    const at = Date.parse(row.observed_at);
    const usable = row.value !== null && Number.isFinite(row.value) && row.value >= 0 && row.value <= 100 && ['valid', 'uncalibrated'].includes(row.quality);
    if (!usable || previousAt !== null && at - previousAt > 120_000) { flush(); previousAt = null; }
    if (!usable) continue;
    current.push(row); previousAt = at;
  }
  flush();
  return { points: points.map((row) => ({ ...position(row), row })), segments };
}

export function PersistedWorkspace() {
  const location = useLocation();
  const navigate = useNavigate();
  const page = location.pathname.startsWith('/app/washrooms/')
    ? { ...persistedPages.find((item) => item.id === 'washroom-detail')!, path: location.pathname }
    : persistedPages.find((item) => item.path === location.pathname) ?? persistedPages[0];
  const routeWashroomId = location.pathname.match(/^\/app\/washrooms\/([0-9a-f-]{36})$/i)?.[1] ?? '';

  const [user, setUser] = useState<User | null>(null);
  const [sessionChecked, setSessionChecked] = useState(false);
  const [rooms, setRooms] = useState<Room[]>([]);
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showAccountSetup, setShowAccountSetup] = useState(false);
  const [inviteToken, setInviteToken] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmNewPassword, setConfirmNewPassword] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const [historyRows, setHistoryRows] = useState<HistoricalReading[]>([]);
  const [historySummary, setHistorySummary] = useState<HistoryMeta | null>(null);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const requests = useRef<{ controller: AbortController | null; generation: number }>({ controller: null, generation: 0 });
  const [facilities, setFacilities] = useState<Array<[string, string]>>([]);
  const [selectedRoom, setSelectedRoom] = useState('');
  const [selectedFacility, setSelectedFacility] = useState('');
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [researchInspections, setResearchInspections] = useState<ResearchInspection[]>([]);
  const [researchExportBusy, setResearchExportBusy] = useState(false);
  const [cleaningRecovery, setCleaningRecovery] = useState<CleaningRecovery | null>(null);
  const [taskTitle, setTaskTitle] = useState('');
  const [taskIncidentId, setTaskIncidentId] = useState('');
  const [taskNote, setTaskNote] = useState('');
  const [assigneeId, setAssigneeId] = useState('');
  const [staff, setStaff] = useState<Staff[]>([]);
  const [analytics, setAnalytics] = useState<AnalyticsReport | null>(null);
  const [analyticsBusy, setAnalyticsBusy] = useState(false);
  const [reportHours, setReportHours] = useState('24');
  const [reportInterval, setReportInterval] = useState('1h');
  const [reportSource, setReportSource] = useState('');
  const [reportWindow, setReportWindow] = useState<{ from: string; to: string } | null>(null);
  const [historyPage, setHistoryPage] = useState(1);
  const [historyMore, setHistoryMore] = useState(false);
  const [historySource, setHistorySource] = useState('live_hardware');
  const trendWindowEnd = Date.now();
  const trendWindowStart = trendWindowEnd - Number(reportHours) * 60 * 60 * 1000;
  const mq135Trend = buildTrendSeries(historyRows, 'mq135', trendWindowStart, trendWindowEnd);
  const mq3Trend = buildTrendSeries(historyRows, 'mq3', trendWindowStart, trendWindowEnd);
  const localTimezone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'local time';
  const historyWindow = useRef<{ from: string; to: string } | null>(null);
  const reportGeneration = useRef(0);
  useEffect(() => () => { reportGeneration.current += 1; }, [user]);
  const [notifications, setNotifications] = useState<InAppNotification[]>([]);
  const [notificationPreferences, setNotificationPreferences] = useState<NotificationPreferences | null>(null);

  const load = useCallback(async () => {
    if (!user) return;
    if (requests.current.controller) return;
    const controller = new AbortController();
    const generation = requests.current.generation;
    requests.current.controller = controller;
    setLoading(true);
    try {
      const [data, summary, alertPage, taskPage, recoveryReport, researchInspectionPage, usersPage, notificationPage, preferences] = await Promise.all([
        requestJson<Snapshot>(`/washrooms/live${selectedFacility ? `?facility_id=${encodeURIComponent(selectedFacility)}` : ''}`, { cache: 'no-store', signal: controller.signal }),
        requestJson<Dashboard>(`/dashboard${selectedFacility ? `?facility_id=${encodeURIComponent(selectedFacility)}` : ''}`, { cache: 'no-store', signal: controller.signal }),
        requestJson<{ items: Incident[] }>('/alerts?page=1&page_size=100', { cache: 'no-store', signal: controller.signal }),
        requestJson<{ items: Task[] }>('/cleaning/tasks?page=1&page_size=100', { cache: 'no-store', signal: controller.signal }),
        requestJson<CleaningRecovery>('/cleaning/recovery?limit=100', { cache: 'no-store', signal: controller.signal }),
        requestJson<{ items: ResearchInspection[] }>('/research/inspections?page=1&page_size=200', { cache: 'no-store', signal: controller.signal }),
        ['super_admin', 'facility_admin'].includes(user.role)
          ? requestJson<{ items: Staff[] }>('/users?page=1&page_size=200', { cache: 'no-store', signal: controller.signal })
          : Promise.resolve({ items: [] as Staff[] }),
        user.organization_id
          ? requestJson<{ items: InAppNotification[] }>('/notifications?page=1&page_size=50', { cache: 'no-store', signal: controller.signal })
          : Promise.resolve({ items: [] as InAppNotification[] }),
        user.organization_id
          ? requestJson<NotificationPreferences>('/notifications/preferences', { cache: 'no-store', signal: controller.signal })
          : Promise.resolve(null),
      ]);
      if (controller.signal.aborted || generation !== requests.current.generation) return;
      if (!selectedFacility) setFacilities(Array.from(new Map(data.items.map((room) => [room.facility.id, room.facility.name])).entries()));
      setRooms(data.items);
      setDashboard(summary);
      setIncidents(alertPage.items);
      setTasks(taskPage.items);
      setCleaningRecovery(recoveryReport);
      setResearchInspections(researchInspectionPage.items);
      setStaff(usersPage.items.filter((item) => item.role === 'maintenance_staff' && item.status === 'active'));
      setNotifications(notificationPage.items);
      setNotificationPreferences(preferences);
      setUpdatedAt(data.generated_at);
      setError('');
    } catch (problem) {
      if (controller.signal.aborted || generation !== requests.current.generation) return;
      if (problem instanceof ApiError && problem.status === 401) {
        setUser(null);
        setRooms([]); setDashboard(null); setHistoryRows([]); setHistorySummary(null); setResearchInspections([]); setHistoryLoaded(false);
        setIncidents([]); setTasks([]); setStaff([]); setNotifications([]);
        setNotificationPreferences(null); setFacilities([]); setSelectedRoom('');
        setSelectedFacility(''); setAnalytics(null); setReportWindow(null); setUpdatedAt(null);
      }
      setError(problem instanceof Error ? problem.message : 'Could not load live readings.');
    } finally {
      if (requests.current.controller === controller) requests.current.controller = null;
      if (generation === requests.current.generation) setLoading(false);
    }
  }, [user, selectedFacility]);

  useEffect(() => {
    let active = true;
    requestJson<User>('/auth/me').then((current) => { if (active) setUser(current); })
      .catch((problem) => { if (active && (!(problem instanceof ApiError) || problem.status !== 401)) setError(problem instanceof Error ? problem.message : 'Could not verify session.'); })
      .finally(() => { if (active) setSessionChecked(true); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!user) return;
    void load();
    const timer = window.setInterval(() => { void load(); }, 5000);
    return () => {
      window.clearInterval(timer);
      requests.current.generation += 1;
      requests.current.controller?.abort();
      requests.current.controller = null;
    };
  }, [user, load]);

  const targetRoom = useMemo(() => rooms.find((room) => room.washroom_id === (routeWashroomId || selectedRoom)) ?? rooms.find((room) => /north wing/i.test(`${room.name} ${room.location_label ?? ''}`) && /washroom\s*1/i.test(room.name)) ?? rooms[0] ?? null, [rooms, routeWashroomId, selectedRoom]);
  const readings = targetRoom?.latest?.readings ?? [];

  useEffect(() => {
    setHistoryRows([]); setHistorySummary(null); setHistoryLoaded(false); setTaskIncidentId(''); setTaskNote('');
  }, [targetRoom?.washroom_id, reportHours, historySource]);

  useEffect(() => {
    reportGeneration.current += 1;
    setAnalytics(null); setReportWindow(null); setHistoryRows([]); setHistorySummary(null);
    setHistoryPage(1); setHistoryMore(false); historyWindow.current = null;
    setHistoryLoaded(false); setHistoryLoading(false); setAnalyticsBusy(false);
  }, [targetRoom?.washroom_id, reportHours, reportInterval, reportSource]);

  async function loadHistory(append = false) {
    if (!targetRoom) return;
    const generation = reportGeneration.current;
    setHistoryLoading(true); setError('');
    try {
      const to = new Date();
      const window = append && historyWindow.current ? historyWindow.current : { from: new Date(to.getTime() - Number(reportHours) * 3600000).toISOString(), to: to.toISOString() };
      historyWindow.current = window;
      const nextPage = append ? historyPage + 1 : 1;
      const query = new URLSearchParams({ ...window, page: String(nextPage), page_size: '200', source_mode: historySource });
      const page = await requestJson<{ items: HistoricalReading[]; has_more: boolean } & HistoryMeta>(`/washrooms/${targetRoom.washroom_id}/history?${query.toString()}`, { cache: 'no-store' });
      if (generation !== reportGeneration.current) return;
      setHistoryRows((current) => append ? [...current, ...page.items] : page.items); setHistorySummary(page); setHistoryLoaded(true); setHistoryPage(nextPage); setHistoryMore(page.has_more);
    } catch (problem) { if (generation === reportGeneration.current) setError(problem instanceof Error ? problem.message : 'Could not load history.'); }
    finally { if (generation === reportGeneration.current) setHistoryLoading(false); }
  }

  useEffect(() => {
    if (page.id === 'washroom-detail' || page.id === 'sensors') void loadHistory();
  }, [page.id, targetRoom?.washroom_id]);

  function analyticsParams(window: { from: string; to: string }, page = 1) {
    const query = new URLSearchParams({ ...window, interval: reportInterval, page: String(page), page_size: '500' });
    if (targetRoom) query.set('washroom_id', targetRoom.washroom_id);
    if (reportSource) query.set('source_mode', reportSource);
    return query;
  }

  async function loadAnalytics(append = false) {
    if (!targetRoom) return;
    const generation = reportGeneration.current;
    const to = new Date();
    const window = append && reportWindow ? reportWindow : { from: new Date(to.getTime() - Number(reportHours) * 3600000).toISOString(), to: to.toISOString() };
    setAnalyticsBusy(true); setError('');
    try {
      const page = append && analytics ? analytics.page + 1 : 1;
      const report = await requestJson<AnalyticsReport>(`/analytics?${analyticsParams(window, page).toString()}`, { cache: 'no-store' });
      if (generation !== reportGeneration.current) return;
      setReportWindow(window);
      setAnalytics((current) => append && current ? { ...report, points: [...current.points, ...report.points] } : report);
    } catch (problem) { if (generation === reportGeneration.current) setError(problem instanceof Error ? problem.message : 'Could not load analytics.'); }
    finally { if (generation === reportGeneration.current) setAnalyticsBusy(false); }
  }

  async function exportAnalytics() {
    if (!targetRoom || !reportWindow) return;
    const generation = reportGeneration.current;
    setAnalyticsBusy(true); setError('');
    try {
      const query = analyticsParams(reportWindow); query.delete('page'); query.delete('page_size');
      const response = await fetch(`${appConfig.apiBaseUrl}/analytics/export.csv?${query.toString()}`, { credentials: 'include' });
      if (!response.ok) throw new Error(`CSV export failed (${response.status}).`);
      const blob = await response.blob();
      if (generation !== reportGeneration.current) return;
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url; link.download = 'iotsense-north-wing-washroom-1-analytics.csv'; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (problem) { if (generation === reportGeneration.current) setError(problem instanceof Error ? problem.message : 'Could not export analytics.'); }
    finally { if (generation === reportGeneration.current) setAnalyticsBusy(false); }
  }

  async function markNotificationRead(notification: InAppNotification) {
    try {
      await requestJson(`/notifications/${notification.id}/read`, { method: 'POST', headers: { 'X-CSRF-Token': csrfToken() } });
      setNotifications((items) => items.map((item) => item.id === notification.id ? { ...item, read_at: new Date().toISOString() } : item));
    } catch (problem) { setError(problem instanceof Error ? problem.message : 'Could not mark notification read.'); }
  }

  async function toggleIncidentNotifications(enabled: boolean) {
    if (!notificationPreferences) return;
    try {
      const updated = await requestJson<NotificationPreferences>('/notifications/preferences', {
        method: 'PUT', headers: { 'X-CSRF-Token': csrfToken() },
        body: { channels: notificationPreferences.channels, quiet_hours: notificationPreferences.quiet_hours, event_preferences: { ...notificationPreferences.event_preferences, incidents: enabled } },
      });
      setNotificationPreferences(updated);
    } catch (problem) { setError(problem instanceof Error ? problem.message : 'Could not save notification preferences.'); }
  }

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError('');
    setNotice('');
    try {
      const current = await requestJson<User>('/auth/login', { method: 'POST', body: { email, password } });
      setUser(current); setPassword('');
    } catch (problem) { setError(problem instanceof Error ? problem.message : 'Sign in failed.'); }
    finally { setBusy(false); }
  }

  async function acceptInvitation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError('');
    setNotice('');
    if (newPassword.length < 12) { setError('Use a password with at least 12 characters.'); return; }
    if (newPassword !== confirmNewPassword) { setError('The passwords do not match.'); return; }
    setBusy(true);
    try {
      await requestJson<void>('/auth/password-reset/confirm', {
        method: 'POST',
        body: { token: inviteToken.trim(), new_password: newPassword },
      });
      setShowAccountSetup(false);
      setInviteToken('');
      setNewPassword('');
      setConfirmNewPassword('');
      setNotice('Account set up. Sign in with your invited email and new password.');
    } catch (problem) { setError(problem instanceof Error ? problem.message : 'Could not set up the account.'); }
    finally { setBusy(false); }
  }

  async function signOut() {
    setBusy(true);
    try { await requestJson<void>('/auth/logout', { method: 'POST', headers: { 'X-CSRF-Token': csrfToken() } }); }
    catch (problem) { setError(problem instanceof Error ? problem.message : 'Sign out failed.'); }
    finally {
      requests.current.generation += 1;
      requests.current.controller?.abort(); requests.current.controller = null;
      reportGeneration.current += 1;
      setUser(null); setRooms([]); setDashboard(null); setHistoryRows([]); setHistorySummary(null); setResearchInspections([]);
      setAnalytics(null); setIncidents([]); setTasks([]); setNotifications([]);
      setNotificationPreferences(null); setFacilities([]); setSelectedRoom('');
      setSelectedFacility(''); setBusy(false);
    }
  }

  async function refreshSession() {
    setBusy(true); setError('');
    try {
      const current = await requestJson<User>('/auth/refresh', { method: 'POST', headers: { 'X-CSRF-Token': csrfToken() } });
      setUser(current);
    } catch (problem) {
      if (problem instanceof ApiError && problem.status === 401) {
        setUser(null);
        setRooms([]); setDashboard(null); setHistoryRows([]); setHistorySummary(null); setResearchInspections([]); setHistoryLoaded(false);
        setIncidents([]); setTasks([]); setStaff([]); setNotifications([]);
        setNotificationPreferences(null); setFacilities([]); setSelectedRoom('');
        setSelectedFacility(''); setAnalytics(null); setReportWindow(null); setUpdatedAt(null);
      }
      setError(problem instanceof Error ? problem.message : 'Session refresh failed.');
    } finally { setBusy(false); }
  }

  async function updateIncident(incident: Incident, action: 'acknowledge' | 'resolve') {
    setBusy(true); setError('');
    try {
      await requestJson(`/alerts/${incident.id}/${action}`, { method: 'POST', headers: { 'X-CSRF-Token': csrfToken() }, body: {} });
      await load();
    } catch (problem) { setError(problem instanceof Error ? problem.message : 'Could not update alert.'); }
    finally { setBusy(false); }
  }

  async function createCleaningTask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!targetRoom || !taskTitle.trim()) return;
    setBusy(true); setError('');
    try {
      await requestJson('/cleaning/tasks', { method: 'POST', headers: { 'X-CSRF-Token': csrfToken() }, body: { washroom_id: targetRoom.washroom_id, title: taskTitle.trim(), assignee_id: assigneeId || null, incident_id: taskIncidentId || null } });
      setTaskTitle(''); setAssigneeId(''); setTaskIncidentId(''); await load();
    } catch (problem) { setError(problem instanceof Error ? problem.message : 'Could not create cleaning task.'); }
    finally { setBusy(false); }
  }

  async function recordResearchInspection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!targetRoom) return;
    const form = event.currentTarget;
    const fields = new FormData(form);
    setBusy(true); setError('');
    try {
      const inspection = await requestJson<ResearchInspection>('/research/inspections', {
        method: 'POST', headers: { 'X-CSRF-Token': csrfToken() }, body: {
          washroom_id: targetRoom.washroom_id,
          inspected_at: new Date(String(fields.get('inspected_at'))).toISOString(),
          protocol_version: String(fields.get('protocol_version') ?? '').trim(),
          condition_label: String(fields.get('condition_label')),
          blinding_status: String(fields.get('blinding_status')),
          note: String(fields.get('note') ?? '').trim() || null,
        },
      });
      setResearchInspections((current) => [inspection, ...current.filter((item) => item.id !== inspection.id)]);
      form.reset();
    } catch (problem) { setError(problem instanceof Error ? problem.message : 'Could not save independent inspection.'); }
    finally { setBusy(false); }
  }

  async function exportResearchBundle() {
    if (!targetRoom || !reportWindow) return;
    setResearchExportBusy(true); setError('');
    try {
      const query = new URLSearchParams({ ...reportWindow, washroom_id: targetRoom.washroom_id });
      const response = await fetch(`${appConfig.apiBaseUrl}/research/export.zip?${query.toString()}`, { credentials: 'include' });
      if (!response.ok) throw new Error(`Research export failed (${response.status}).`);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a'); link.href = url; link.download = 'iotsense-research-export.zip'; link.click(); URL.revokeObjectURL(url);
    } catch (problem) { setError(problem instanceof Error ? problem.message : 'Could not export research bundle.'); }
    finally { setResearchExportBusy(false); }
  }
  async function updateTask(task: Task, action: 'start' | 'complete' | 'cancel') {
    if (action === 'cancel' && !taskNote.trim()) { setError('Enter a cancellation reason in the task note field.'); return; }
    setBusy(true); setError('');
    try {
      await requestJson(`/cleaning/tasks/${task.id}/${action}`, { method: 'POST', headers: { 'X-CSRF-Token': csrfToken() }, ...(action === 'complete' ? { body: { note: taskNote.trim() || null } } : action === 'cancel' ? { body: { reason: taskNote.trim() } } : {}) });
      await load();
    } catch (problem) { setError(problem instanceof Error ? problem.message : 'Could not update cleaning task.'); }
    finally { setBusy(false); }
  }

  async function confirmCleaning(task: Task, outcome: 'confirmed' | 'rework_required') {
    if (!taskNote.trim()) { setError('Enter an independent inspection note before recording the result.'); return; }
    setBusy(true); setError('');
    try {
      await requestJson(`/cleaning/tasks/${task.id}/confirm`, { method: 'POST', headers: { 'X-CSRF-Token': csrfToken() }, body: { outcome, note: taskNote.trim() } });
      setTaskNote(''); await load();
    } catch (problem) { setError(problem instanceof Error ? problem.message : 'Could not record independent inspection.'); }
    finally { setBusy(false); }
  }
  const referenceKey = JSON.stringify(['mq135-reference-v1', user?.id, targetRoom?.washroom_id, appConfig.roomReference.deviceId])
  const [windowData,setWindowData] = useState<{key:string; points:ReferencePoint[]}>({key:'',points:[]})
  const [custom,setCustom] = useState<{key:string;index:number}|null>(null)
  const [storageError,setStorageError] = useState(false)
  useEffect(()=>{
    setStorageError(false)
    try {
      const index = Number(localStorage.getItem(referenceKey))
      setCustom(index>0 && index<100 ? {key:referenceKey,index} : null)
    } catch { setStorageError(true) }
  },[referenceKey])
  // Expire the live view even when a request stalls and the polling state stops changing.
  const [,tick] = useState(0)
  useEffect(()=>{
    if (!targetRoom?.latest) return
    const timer = window.setTimeout(()=>tick(n=>n+1), Math.max(0, Date.parse(targetRoom.latest.observed_at)+30001-Date.now()))
    return ()=>window.clearTimeout(timer)
  },[targetRoom?.latest?.observed_at])
  const now = Date.now()
  const points=useMemo(()=>collectReference(windowData.key===referenceKey?windowData.points:[],targetRoom?.latest,appConfig.roomReference),[windowData,referenceKey,targetRoom?.latest])
  useEffect(()=>{
    if (windowData.key!==referenceKey || (points!==windowData.points && (points.length || windowData.points.length))) {
      setWindowData({key:referenceKey,points})
    }
  },[referenceKey,points,windowData])
  const candidate=stableReference(points)
  const reference=custom?.key===referenceKey?{deviceId:appConfig.roomReference.deviceId,index:custom.index}:appConfig.roomReference
  function saveReference(index:number|null){
    try {
      if(index===null) localStorage.removeItem(referenceKey)
      else {
        if(Date.now()-points[points.length-1].at>30000) return
        localStorage.setItem(referenceKey,String(index))
      }
      setCustom(index===null?null:{key:referenceKey,index})
    } catch { setStorageError(true) }
  }
  if (!sessionChecked) return <main className="api-workspace board"><section className="api-card"><h1>IoTSense</h1><p>Checking your workspace session…</p></section></main>;
  if (!user) return <main className="api-workspace board"><section className="api-login api-card">
<b>IoTSense</b>
    <h1>{showAccountSetup ? 'Create your account' : 'Sign in to view live readings'}</h1><p>{showAccountSetup ? 'Enter the invitation token sent by your IoTSense administrator and choose a password.' : 'Use your IoTSense workspace account. Readings come from the connected ESP32 device and are scoped to your organization.'}</p>
    {error && <div className="api-error" role="alert">{error}</div>}
    {notice && <p role="status">{notice}</p>}
    {showAccountSetup ? <form onSubmit={acceptInvitation}>
      <label>Invitation token<input required autoComplete="one-time-code" value={inviteToken} onChange={(event) => setInviteToken(event.target.value)} /></label>
      <label>New password<input required minLength={12} type="password" autoComplete="new-password" value={newPassword} onChange={(event) => setNewPassword(event.target.value)} /></label>
      <label>Confirm password<input required minLength={12} type="password" autoComplete="new-password" value={confirmNewPassword} onChange={(event) => setConfirmNewPassword(event.target.value)} /></label>
      <button className="button button-primary" disabled={busy}>{busy ? 'Creating account…' : 'Create account'}</button>
      <button className="button" type="button" onClick={() => { setShowAccountSetup(false); setError(''); }}>Back to sign in</button>
    </form> : <>
      <form onSubmit={signIn}><label>Email address<input required type="email" autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} /></label><label>Password<input required type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} /></label><button className="button button-primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button></form>

      <button className="button" type="button" onClick={() => { setShowAccountSetup(true); setError(''); setNotice(''); }}>Create account with invitation</button>
    </>}
  </section></main>;

  const device = targetRoom?.devices.find((item) => item.id === targetRoom.latest?.device_id) ?? targetRoom?.devices[0];
  const latest = targetRoom?.latest;
  const reporting = Boolean(device && ['online','degraded'].includes(device.status) && latest &&
    [latest.observed_at,latest.received_at].every(t=>now-Date.parse(t)>=0 && now-Date.parse(t)<=30000))
  const cards = readings.length ? readings : [
    { sensor_key: 'mq135', metric: 'analog_raw', value: null, unit: 'count', quality: 'missing', metadata: {} },
    { sensor_key: 'mq3', metric: 'analog_raw', value: null, unit: 'count', quality: 'missing', metadata: {} },
    { sensor_key: 'bme680', metric: 'temperature_c', value: null, unit: 'Cel', quality: 'missing', metadata: {} },
    { sensor_key: 'bme680', metric: 'relative_humidity_pct', value: null, unit: '%', quality: 'missing', metadata: {} },
    { sensor_key: 'bme680', metric: 'pressure_pa', value: null, unit: 'Pa', quality: 'missing', metadata: {} },
    { sensor_key: 'bme680', metric: 'gas_resistance_ohm', value: null, unit: 'Ohm', quality: 'missing', metadata: {} },
    ] as Reading[];

  const provisionalByRoom = new Map(rooms.map((room) => [room.washroom_id, provisionalHygiene(room.latest, room===targetRoom?reference:appConfig.roomReference,now,room===targetRoom?points:[])]));
  const provisional = targetRoom ? provisionalByRoom.get(targetRoom.washroom_id) : null;
  const primaryEnvironment = targetRoom?.cause_indicators?.external_context.filter((item) => /_(temperature_2m|relative_humidity_2m|surface_pressure)$/.test(item.key)) ?? [];
  const outdoorAirQuality = targetRoom?.cause_indicators?.external_context.filter((item) => !/_(temperature_2m|relative_humidity_2m|surface_pressure)$/.test(item.key)) ?? [];
  const formatOutdoor = (reading: ExternalContext) =>
    reading.quality === 'valid' && Number.isFinite(reading.value)
      ? reading.value.toLocaleString('en-IN') + (reading.unit === 'USAQI' ? '' : ' ' + reading.unit)
      : reading.quality === 'stale' ? 'Out of date' : 'No data';
  const outdoor = (label: string, metric: string) => ({
    label, reading: [...primaryEnvironment, ...outdoorAirQuality].find(item => item.key.endsWith('_' + metric))
  });
  const environment = [
    outdoor('Temperature', 'temperature_2m'), outdoor('Humidity', 'relative_humidity_2m'),
    outdoor('Carbon monoxide (CO)', 'carbon_monoxide')
  ];
  const additional = [
    outdoor('Pressure', 'surface_pressure'), outdoor('NO₂', 'nitrogen_dioxide'),
    outdoor('SO₂', 'sulphur_dioxide'), outdoor('Ozone', 'ozone'),
    outdoor('PM2.5', 'pm2_5'), outdoor('Air quality index (US)', 'us_aqi')
  ];
  const roomConfirmations = targetRoom ? cleaningRecovery?.items.filter((item) => item.washroom_id === targetRoom.washroom_id) ?? [] : [];
  const roomConfirmedCount = roomConfirmations.filter((item) => item.outcome === 'confirmed').length;
  const roomRecoveredDurations = roomConfirmations.filter((item) => item.outcome === 'confirmed' && item.recovery_seconds !== null).map((item) => item.recovery_seconds as number).sort((a, b) => a - b);
  const roomRecoveryMedian = roomRecoveredDurations.length ? roomRecoveredDurations.length % 2 ? roomRecoveredDurations[Math.floor(roomRecoveredDurations.length / 2)] : (roomRecoveredDurations[roomRecoveredDurations.length / 2 - 1] + roomRecoveredDurations[roomRecoveredDurations.length / 2]) / 2 : null;
  const overview=['dashboard','washrooms','washroom-detail'].includes(page.id)
  const sensors=['devices','settings','sensors'].includes(page.id)
  const trends=['history','analytics'].includes(page.id)
  const simulated=latest?.source_mode==='simulation'
  const score=reporting && (!targetRoom?.hygiene_score?.source_mode || targetRoom.hygiene_score.value==null || targetRoom.hygiene_score.source_mode===latest?.source_mode) ? targetRoom?.hygiene_score?.value ?? provisional?.score : null
  const estimate=score!=null && targetRoom?.hygiene_score?.value==null
  const condition=score==null?'Awaiting readings':estimate?provisional?.classification:targetRoom?.hygiene_score?.classification
  const localTasks=tasks.filter(t=>t.washroom_id===targetRoom?.washroom_id)
  const alerts=incidents.filter(i=>i.washroom_id===targetRoom?.washroom_id)
  const open=alerts.filter(i=>i.status!=='resolved' && i.status!=='closed')
  const times=localTasks.flatMap(t=>t.completed_at?[t.completed_at]:[]).sort().reverse()
  const active=localTasks.find(t=>t.status==='in_progress' && (['super_admin','facility_admin'].includes(user.role)||t.assignee_id===user.id))
  const response=(id:string,at:string)=>{
    const first=localTasks.filter(t=>t.incident_id===id&&t.started_at).map(t=>Date.parse(t.started_at!)).sort((a,b)=>a-b)[0]
    return first>=Date.parse(at)?(first-Date.parse(at))/60000:null
  }
  const durations=alerts.flatMap(i=>response(i.id,i.opened_at)??[])
  const channels=[
    ['Air quality','mq135','relative_index','/100'],
    ['Alcohol response','mq3','relative_index','/100'],
    ['Temperature','bme680','temperature_c','°C'],
    ['Humidity','bme680','relative_humidity_pct','%'],
    ['Gas resistance','bme680','gas_resistance_ohm','Ω']
  ].map(([label,key,metric,unit])=>{
    const r=readings.find(v=>v.sensor_key===key&&v.metric===metric)
    const value=reporting&&r&&['valid','uncalibrated'].includes(r.quality)&&Number.isFinite(r.value)?r.value:null
    const state=!reporting?'Offline':value!=null?'Online':r&&r.quality!=='missing'?r.quality.replaceAll('_',' '):'Offline'
    return {label,key,value,state,unit}
  })
  const time=(date:string)=>new Date(date).toLocaleString('en-IN',{day:'numeric',month:'short',hour:'numeric',minute:'2-digit',second:'2-digit',timeZone:'Asia/Kolkata'})+' IST'
  const nav=[['Overview',0],['Trends',4],['Cleaning',6],['Sensors',3]] as const
  const name=targetRoom?.name.replace(/\s*·\s*/g,', ')
  const mqIndex = comparisonIndex(latest,reference,now,points)
  const delta = estimate && mqIndex != null ? mqIndex - reference.index : null
  const attention=open.length>0||['dirty','moderate'].includes(condition?.toLowerCase()??'')
  return <div className="board">
    <header><div className="rail"><strong>IoTSense</strong><nav aria-label="Main navigation">{nav.map(([label,index])=>{
      
      const chosen=label===(overview?'Overview':trends?'Trends':sensors?'Sensors':'Cleaning')
      const item=chosen?page:persistedPages[index]
      return <button key={label} aria-current={page.id === item.id ? 'page' : undefined} onClick={()=>{if(targetRoom)setSelectedRoom(targetRoom.washroom_id);navigate(persistedPages[index].path)}}>{label}</button>
    })}</nav><span className={reporting&&!simulated?'good':''}>{simulated?'Simulation':reporting?'Live':latest?'Offline':'Waiting'}</span><button disabled={busy} onClick={()=>void signOut()}>Sign out</button></div></header>
    <main className="api-workspace" id={'persisted-'+page.id}>
    {error&&<div className="api-error" role="alert">{error}</div>}
    {notice&&<p role="status">{notice}</p>}
    {(simulated||targetRoom?.hygiene_score?.source_mode==='simulation'||(trends&&(historySource==='simulation'||reportSource==='simulation')))&&<p className="warning">Simulated data</p>}
    <div data-testid="api-dashboard-title" className="spread"><div><small>{targetRoom?.facility.name}</small><h1>{overview?name??'Overview':(trends?'Trends':sensors?'Sensors':'Cleaning')+' — '+(name??'')}</h1></div>
    <div className="filters">{rooms.length>1&&<><label className="api-facility-filter">Washroom<select aria-label="Select washroom" value={targetRoom?.washroom_id ?? ''} onChange={(event) => { const id = event.target.value; if (page.id === 'washroom-detail') navigate(`/app/washrooms/${id}`); else setSelectedRoom(id); }}>{rooms.map((room) => <option key={room.washroom_id} value={room.washroom_id}>{room.name}</option>)}</select></label></>}{facilities.length>1 && <label className="api-facility-filter">Facility<select aria-label="Filter by facility" value={selectedFacility} onChange={(event) => setSelectedFacility(event.target.value)}><option value="">All facilities</option>{facilities.map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label>}
    {latest?<span>Updated {time(latest.observed_at)}</span>:updatedAt&&<span>Checked {time(updatedAt)}</span>}</div></div>
    {!targetRoom?<p className="sheet">{loading?'Loading washrooms…':'No washrooms in this selection.'}</p>:<>
    {!reporting&&<p className="warning">{latest?'Device data is stale. Check the ESP32 connection.':'Waiting for the first device reading.'}</p>}
    {overview&&<>
    <div data-testid="api-dashboard-score" className="pair">
      <section className="sheet dial">
        <h2>{estimate?'Clean-room reference match':'Hygiene score'}</h2>
        <svg viewBox="0 0 240 125" aria-hidden="true">
          <path d="M12 118 A108 108 0 0 1 228 118" pathLength="100" className="track"/>
          {estimate&&<path d="M12 118 A108 108 0 0 1 228 118" pathLength="100" strokeDasharray={String(score)+" 100"} style={{stroke:"var(--teal)"}}/>}
          {score!=null&&<circle cx="12" cy="118" r="8" transform={'rotate('+score*1.8+' 120 118)'}/>}
          <text x="120" y="100" textAnchor="middle">{score??'—'}</text>
        </svg>
        <b>{condition}</b><small>{simulated?'Simulated score':estimate?'MQ-135 comparison only. Odor and hygiene are unverified.':score!=null?'Operational score out of 100':'No current score'}</small>
      </section>
      <section className="sheet attention"><h2>What needs attention</h2>
        <strong>{open[0]?.title??(!reporting?'Device offline':attention?'Inspect the washroom':score==null?'Score pending':'No open alerts')}</strong>
        <p>{!reporting?'Check USB power and the gateway.':delta!=null && !open.length ?
          (points.length>=3 && now-points[points.length-3].at<=40000?'MQ-135 median (3 readings)':'MQ-135 reading')+' '+mqIndex?.toFixed(2)+' is '+Math.abs(delta).toFixed(2)+' points '+(delta<0?'below':delta>0?'above':'from')+' the saved reference of '+reference.index+'. This difference alone does not indicate odor.' :
          targetRoom.cause_indicators?.local_indicators[0]?.label??(attention?'Inspect the room and check ventilation.':'Keep the usual cleaning schedule.')}</p>
        {estimate&&<details><summary>Room reference settings</summary>
          <p>Only save in a known clean room after the sensor settles. This changes the comparison on this browser only.</p>
          <p>{points.length<12?points.length+' of 12 readings collected. Keep this page open for about two minutes.':candidate==null?'Signal is still shifting. Waiting for a stable median.':'Recent median: '+candidate}</p>
          <button disabled={candidate==null||storageError} onClick={()=>saveReference(candidate)}>Save clean-room median</button>
          {custom?.key===referenceKey&&<button onClick={()=>saveReference(null)}>Restore {appConfig.roomReference.index}</button>}
          {storageError&&<p role="alert">Browser storage unavailable.</p>}
        </details>}
        <p>{times.length?'Last cleaned '+time(times[0]):'No recent cleaning recorded'}</p>
        {active&&!simulated?<button className="primary" disabled={busy} onClick={()=>void updateTask(active,'complete')}>Mark as cleaned</button>:<button onClick={()=>navigate('/app/alerts')}>View cleaning tasks</button>}
      </section>
    </div>
    <section data-testid="api-primary-metrics" className="sheet">
      <h2>Current readings</h2>
      <div className="channels">
        {channels.filter(c=>c.key!=='bme680'||c.value!=null).map(c=><div key={c.label}>
          <span>{c.label}</span>
          <strong>{c.value==null?c.state:c.value.toLocaleString('en-IN')+' '+c.unit}</strong>
          {c.key==='bme680'?<small>Indoor BME680</small>:<div className="meter">{c.value!=null&&<i style={{width:Math.min(100,Math.max(0,c.value))+'%'}}/>}</div>}
        </div>)}
        {environment.map(({label,reading})=><div key={label}>
          <span>{label}</span>
          <strong>{reading ? formatOutdoor(reading) : 'No data'}</strong>
          <small>Outdoor API{reading?.observed_at?' · '+time(reading.observed_at):''}</small>
        </div>)}
      </div>
      <small>MQ readings show the latest sample. Reference match uses the median once three readings arrive. Outdoor conditions are excluded from the hygiene score.</small>
    </section>
    <Suspense fallback={<p>Loading trends…</p>}><RoomCharts key={targetRoom.washroom_id} room={targetRoom.washroom_id} overview markers={simulated?[]:times} source={simulated?'simulation':'live_hardware'}/></Suspense>
    <section data-testid="api-dashboard-secondary" className="sheet outdoor">
      <b>Outdoor air and pressure</b>
      {additional.map(({label,reading})=>reading&&<span key={label}>{label} <b>{formatOutdoor(reading)}</b></span>)}
      {!additional.some(item=>item.reading)&&<span>No outdoor observations available</span>}
    </section>
    {dashboard&&rooms.length>1&&<section>        <section className="api-card api-room-list" id="persisted-rooms"><div className="api-section-heading"><div><h2>Washroom status</h2><p>Current device reporting and stored score by washroom.</p></div></div>{dashboard.washrooms.map((room) => <div className="api-room-row" key={room.id}><div><b>{room.name}</b><small>{room.facility_name}</small></div><span>{room.score?.value == null ? (provisionalByRoom.get(room.id) ? 'Reference match · ' + provisionalByRoom.get(room.id)?.score + ' · ' + provisionalByRoom.get(room.id)?.classification : 'No score') : `${room.score.value} · ${room.status}`}</span><span>{room.device_reporting ? room.device_status === 'degraded' ? 'Reporting · degraded' : 'Reporting' : room.device_status === 'not_configured' ? 'No device assigned' : room.last_telemetry_at ? 'Stale / offline' : 'Waiting for device'}</span><small>{room.last_telemetry_at ? new Date(room.last_telemetry_at).toLocaleString() : 'No telemetry yet'}</small><button className="button button-secondary" onClick={() => { setSelectedRoom(room.id); navigate(`/app/washrooms/${room.id}`); }}>View details</button></div>)}</section></section>}
    </>}
    {sensors&&<>
    <section className="sheet"><h2>Sensor connections</h2><div className="diagram"><b>ESP32<br/>{reporting?'Reporting':'Offline'}</b><div>{['mq135','mq3','bme680'].map((key,i)=>{
      const states=channels.filter(c=>c.key===key).map(c=>c.state)
      return <div className="spread" key={key}><b>{['MQ-135','MQ-3','BME680'][i]}</b>{new Set(states).size===1?states[0]:'Partial readings'}</div>
    })}</div></div></section>
    <details className="sheet"><summary>Technical details</summary>
    <p>Raw ADC counts and Relative response index are separate measurements.</p>
              {targetRoom.hygiene_score?.value != null && targetRoom.hygiene_score.explanation.slice(0, 2).map((line, index) => <small key={`${index}-${line}`}>{line}</small>)}<div className="api-device-details-content"><div><span className="api-eyebrow">TELEMETRY</span><p>{latest ? `${latest.source_mode.replaceAll('_', ' ')} · sequence ${latest.sequence} · firmware ${latest.firmware_version} · received ${new Date(latest.received_at).toLocaleString()}` : 'No telemetry has been received.'}</p></div><h3 className="api-detail-subheading">MQ electrical measurements</h3><div className="api-electrical-grid">{(['mq135', 'mq3'] as const).map((sensorKey) => { const raw = cards.find((reading) => reading.sensor_key === sensorKey && reading.metric === 'analog_raw'); const adcMv = metadataNumber(raw, 'adc_mv'); const averageRaw = metadataNumber(raw, 'average_raw'); const averageMv = metadataNumber(raw, 'average_mv'); return <article className="api-card api-electrical-card" key={sensorKey}><strong>{sensorKey === 'mq135' ? 'MQ-135' : 'MQ-3'}</strong><div><span>Calibrated ADC voltage</span><b>{adcMv === null ? 'Unavailable' : `${adcMv} mV`}</b></div><div><span>Averaged raw ADC</span><b>{averageRaw === null ? 'Unavailable' : `${averageRaw} counts`}</b></div><div><span>Averaged ADC voltage</span><b>{averageMv === null ? 'Unavailable' : `${averageMv} mV`}</b></div><small>Raw sample remains {raw?.value == null ? 'unavailable' : `${raw.value} counts`} and is not replaced by averaged values.</small></article>; })}</div><div className="api-reading-grid">{cards.filter((reading) => (reading.sensor_key !== 'bme680' && reading.metric !== 'relative_index') || reading.sensor_key === 'bme680' && reading.value != null).map((reading, index) => <article className="api-card api-reading" key={`${reading.sensor_key}-${reading.metric}-${index}`}><small>{readingName(reading)}</small><strong>{displayValue(reading)}</strong><span className={`api-quality quality-${reading.quality}`}>{reading.quality.replaceAll('_', ' ')}</span><p>{latest?.source_mode === 'simulation' ? 'Simulation' : sourceLabel(reading)}{!reporting && latest ? ' · Last recorded' : ''}</p></article>)}</div></div></details>
    <p>External facility context. Modeled outdoor provider data is separate from indoor sensor measurements and hygiene scoring.</p>
            {sensors && outdoorAirQuality.length > 0 && <details className="api-card api-device-details"><summary>Outdoor air-quality context · provider observations</summary><div className="api-device-details-content"><p className="api-subtle">Outdoor facility context only. These values do not represent indoor washroom air or BME680 gas resistance.</p><div className="api-environment-grid">{outdoorAirQuality.map((item) => <article className="api-card api-environment-reading" key={item.key}><small>{item.label.replace('Modeled outdoor context · ', '')}</small><strong>{Number(item.value.toFixed(2))} {item.unit}</strong><span className={`api-quality quality-${item.quality}`}>{item.quality.replaceAll('_', ' ')}</span><small>Outdoor API · {item.source.replaceAll('_', ' ')}{item.observed_at ? ` · ${new Date(item.observed_at).toLocaleString()}` : ''}</small></article>)}</div></div></details>}      {(page.id === 'washroom-detail' || page.id === 'sensors') && <section className="api-card api-history api-detail-history" aria-live="polite"><div className="api-section-heading"><div><h2>{page.id === 'sensors' ? 'Recent sensor measurements' : 'Recent washroom measurements'}</h2><p>Latest persisted observations for {targetRoom.name}. Values retain their original units, quality, and source.</p></div><button className="button button-secondary" onClick={() => void loadHistory()} disabled={historyLoading}>{historyLoading ? 'Refreshing…' : historyLoaded ? 'Refresh' : 'Load recent readings'}</button></div>{historyLoading && !historyLoaded ? <p className="api-subtle">Loading persisted readings…</p> : historyRows.length ? <div className="table-wrap"><table><thead><tr><th>Observed</th><th>Sensor</th><th>Value</th><th>Quality</th><th>Source</th></tr></thead><tbody>{historyRows.slice(0, 10).map((row) => <tr key={`${row.event_id}-${row.sensor_key}-${row.metric}`}><td>{new Date(row.observed_at).toLocaleString()}</td><td>{readingName(row)}</td><td>{displayValue(row)}</td><td>{row.quality.replaceAll('_', ' ')}</td><td>{row.source_mode.replaceAll('_', ' ')}</td></tr>)}</tbody></table></div> : <p className="api-subtle">No previous measurements are available for this washroom in the selected time window.</p>}</section>}      {(page.id === 'devices' || page.id === 'sensors') && cards.some((reading) => reading.sensor_key === 'bme680' && reading.value == null) && <details className="api-card api-context-panel" open={page.id === 'devices'}><summary>BME680 hardware · unavailable channels</summary><div className="api-reading-grid">{cards.filter((reading) => reading.sensor_key === 'bme680' && reading.value == null).map((reading) => <article className="api-card api-reading" key={reading.metric}><small>{readingName(reading)}</small><strong>Unavailable</strong><span className={`api-quality quality-${reading.quality}`}>{reading.quality.replaceAll('_', ' ')}</span></article>)}</div></details>}
    <details className="sheet"><summary>Settings</summary><button disabled={busy} onClick={()=>void refreshSession()}>Renew session</button>      {user.organization_id && <section className="api-card api-operations"><div className="api-section-heading"><div><h2>In-app notifications</h2><p>Incident notices are persisted once per recipient; email delivery is not enabled.</p></div><label className="api-preference-toggle"><input type="checkbox" checked={notificationPreferences?.event_preferences.incidents !== false} onChange={(event) => void toggleIncidentNotifications(event.target.checked)} />Incident notifications</label></div>{notifications.map((notification) => <div className="api-operation-row" key={notification.id}><div><b>{notification.title}</b><small>{notification.body}</small><small>{new Date(notification.created_at).toLocaleString()}{notification.read_at ? ' · read' : ' · unread'}</small></div>{!notification.read_at && <button className="button button-secondary" onClick={() => void markNotificationRead(notification)}>Mark read</button>}</div>)}{notifications.length === 0 && <p className="api-subtle">No notifications yet.</p>}{notificationPreferences && <p className="api-subtle">{notificationPreferences.delivery_note}</p>}</section>}</details></>}
    {trends&&<><Suspense fallback={<p>Loading trends…</p>}><RoomCharts key={targetRoom.washroom_id} room={targetRoom.washroom_id} overview={false} markers={historySource==='simulation'?[]:times} source={historySource}/></Suspense>
    <details className="sheet"><summary>Show data</summary>      {page.id === 'history' && <>
      <section className="api-history-header" id="persisted-history"><div><h2>Reading history</h2><p>Time-bounded backend records using the selected report time range.</p></div><button className="button button-secondary" onClick={() => void loadHistory()} disabled={historyLoading}>{historyLoading ? 'Loading…' : historyLoaded ? 'Refresh history' : 'Load history'}</button></section>
      <div className="api-history-filters"><label>Time range<select aria-label="History time range" value={reportHours} onChange={(event) => setReportHours(event.target.value)}><option value="1">Last hour</option><option value="24">Last 24 hours</option><option value="168">Last 7 days</option></select></label><label>History source<select aria-label="History source" value={historySource} onChange={(event) => setHistorySource(event.target.value)}><option value="live_hardware">Physical hardware</option><option value="simulation">Simulation only</option><option value="all">All accepted sources</option></select></label></div>
      {historyLoaded && <section className="api-card api-history-trend"><div className="api-section-heading"><div><h2>MQ relative response</h2><p>Stored relative indices from the selected source and time range. They are not gas concentrations.</p></div></div>{historyRows.some((row) => row.metric === 'relative_index') ? <><svg viewBox="0 0 720 190" role="img" aria-label="MQ-135 and MQ-3 relative response index, from zero to one hundred. Missing or invalid intervals are not connected."><line className="api-trend-grid" x1="12" x2="708" y1="24" y2="24"/><line className="api-trend-grid" x1="12" x2="708" y1="96" y2="96"/><line className="api-trend-grid" x1="12" x2="708" y1="168" y2="168"/><text x="0" y="28">100</text><text x="2" y="100">50</text><text x="6" y="172">0</text>{[...mq135Trend.segments.map((segment) => <polyline key={`mq135-${segment}`} className="api-trend-line api-trend-mq135" points={segment}/>), ...mq3Trend.segments.map((segment) => <polyline key={`mq3-${segment}`} className="api-trend-line api-trend-mq3" points={segment}/>), ...mq135Trend.points.map((point, index) => <circle key={`mq135-point-${index}`} className="api-trend-point api-trend-mq135" cx={point.x} cy={point.y} r="2.5"/>), ...mq3Trend.points.map((point, index) => <circle key={`mq3-point-${index}`} className="api-trend-point api-trend-mq3" cx={point.x} cy={point.y} r="2.5"/>) ]}</svg><div className="api-trend-legend"><span><i className="api-trend-mq135"/>MQ-135</span><span><i className="api-trend-mq3"/>MQ-3</span><span>Observed samples only · gaps over 2 minutes and invalid records are left unconnected.</span></div><p className="api-subtle">MQ-135: {mq135Trend.points.length} usable samples. MQ-3: {mq3Trend.points.length} usable samples. Index calibration remains unvalidated.</p></> : <p className="api-subtle">No relative-index observations are available in this range. No trend values have been inferred.</p>}<p className="api-subtle">An approved hygiene-score history series is not present in the sensor-history response, so no historical hygiene score is plotted here.</p></section>}
      {historyLoaded && <section className="api-card api-history"><div className="table-wrap"><table><thead><tr><th>Observed ({localTimezone})</th><th>Sensor</th><th>Value</th><th>Quality</th><th>Source</th></tr></thead><tbody>{historyRows.map((row) => <tr key={`${row.event_id}-${row.sensor_key}-${row.metric}`}><td>{new Date(row.observed_at).toLocaleString()}</td><td>{readingName(row)}</td><td>{displayValue(row)}</td><td>{row.quality.replaceAll('_', ' ')}</td><td>{row.source_mode.replaceAll('_', ' ')}</td></tr>)}</tbody></table>{historyRows.length === 0 && <p className="api-subtle">No stored readings in the selected period.</p>}</div></section>}
      {historyLoaded && historySummary && <p className="api-subtle">{historySummary.total} reading records across {historySummary.accepted_telemetry_events} accepted events; {historySummary.events_without_observations} accepted events have no observations. Page shows {historyRows.length} of {historySummary.total}. Source/quality denominators: {historySummary.denominators.map((item) => `${item.source_mode}/${item.quality} ${item.record_count}`).join(", ") || "none"}.</p>}
      {page.id === 'history' && historyLoaded && historyMore && <button className="button button-secondary" disabled={historyLoading} onClick={() => void loadHistory(true)}>Load more history</button>}
      </>}
    <button onClick={()=>navigate(page.id==='history'?'/app/analytics':'/app/reading-history')}>{page.id==='history'?'Reports and CSV':'Reading history'}</button>
          {page.id === 'analytics' && <>
       <section className="api-history-header" id="persisted-analytics"><div><h2>Stored analytics</h2><p>Device telemetry aggregates retain source and quality labels; modeled outdoor context is separate and not included in these exports.</p></div><div className="api-action-group"><label>Time range<select aria-label="Report time range" value={reportHours} onChange={(event) => setReportHours(event.target.value)}><option value="1">Last hour</option><option value="24">Last 24 hours</option><option value="168">Last 7 days</option></select></label><label>Interval<select aria-label="Report interval" value={reportInterval} onChange={(event) => setReportInterval(event.target.value)}><option value="5m">5 minutes</option><option value="1h">Hour</option><option value="1d">Day</option></select></label><label>Source<select aria-label="Report source" value={reportSource} onChange={(event) => setReportSource(event.target.value)}><option value="">All sources</option><option value="live_hardware">Physical hardware</option><option value="simulation">Simulation</option></select></label><button className="button button-secondary" onClick={() => void loadAnalytics()} disabled={analyticsBusy}>Load report</button><button className="button button-secondary" onClick={() => void exportAnalytics()} disabled={analyticsBusy || !reportWindow}>Download CSV</button><button className="button button-secondary" onClick={() => void exportResearchBundle()} disabled={researchExportBusy || !reportWindow}>{researchExportBusy ? "Preparing..." : "Download research files"}</button></div></section>
      {analytics?.has_more && <button className="button button-secondary" disabled={analyticsBusy} onClick={() => void loadAnalytics(true)}>Load more report rows</button>}{analytics && <><section className="api-summary-grid api-analytics-summary"><article className="api-card"><small>Incidents opened</small><strong>{analytics.summary.incidents_opened}</strong></article><article className="api-card"><small>Incidents resolved</small><strong>{analytics.summary.incidents_resolved}</strong></article><article className="api-card"><small>Cleaning tasks completed</small><strong>{analytics.summary.cleaning_tasks_completed}</strong></article><article className="api-card"><small>Device coverage · reporting / configured</small><strong>{analytics.summary.device_reporting_coverage_percent == null ? '—' : `${analytics.summary.device_reporting_coverage_percent}%`}</strong></article><article className="api-card"><small>Average alert response</small><strong>{analytics.summary.average_incident_response_seconds == null ? '—' : `${Math.round(analytics.summary.average_incident_response_seconds / 60)} min`}</strong></article><article className="api-card"><small>Average task duration</small><strong>{analytics.summary.average_cleaning_task_seconds == null ? '—' : `${Math.round(analytics.summary.average_cleaning_task_seconds / 60)} min`}</strong></article></section><section className="api-card api-history"><div className="table-wrap"><table><thead><tr><th>Bucket (UTC)</th><th>Washroom ID</th><th>Metric / algorithm</th><th>Average</th><th>Unit</th><th>Quality</th><th>Source</th><th>Samples</th></tr></thead><tbody>{analytics.points.map((point, index) => <tr key={`${point.observed_at}-${point.metric}-${point.quality}-${point.source_mode}-${index}`}><td>{new Date(point.observed_at).toISOString()}</td><td>{targetRoom.name}</td><td>{point.metric}</td><td>{point.value == null ? 'Unavailable' : Number(point.value.toFixed(3))}</td><td>{point.unit}</td><td>{point.quality.replaceAll('_', ' ')}</td><td>{point.source_mode.replaceAll('_', ' ')}</td><td>{point.sample_count}</td></tr>)}</tbody></table>{analytics.points.length === 0 && <p className="api-subtle">No persisted observations in this UTC window.</p>}</div></section></>}
      </>}</details></>}
    {page.id==='operations'&&<section className="sheet">
      <div className="channels"><div>Open alerts<strong>{open.length}</strong></div><div>Cleanings today<strong>{times.filter(t=>new Date(t).toLocaleDateString('en-IN',{timeZone:'Asia/Kolkata'})===new Date().toLocaleDateString('en-IN',{timeZone:'Asia/Kolkata'})).length}</strong></div><div>Average time to start<strong>{durations.length?Math.round(durations.reduce((s,n)=>s+n,0)/durations.length)+' min':'—'}</strong></div></div>
      <h2>Recent activity</h2>
      {!alerts.length&&<p>No alerts yet. Alerts appear when configured limits are reached.</p>}
      {[...alerts.map(i=>({at:i.opened_at,label:'Alert raised — '+i.title+(response(i.id,i.opened_at)!=null?' · Response '+Math.round(response(i.id,i.opened_at)!)+' min':'')})),...localTasks.flatMap(t=>[...(t.started_at?[{at:t.started_at,label:'Cleaning started'}]:[]),...(t.completed_at?[{at:t.completed_at,label:'Cleaned'}]:[])])].sort((a,b)=>b.at.localeCompare(a.at)).slice(0,12).map((e,i)=><div className="spread event" key={i}>{e.label}<small>{time(e.at)}</small></div>)}
      <small>Based on the latest tasks and alerts returned for this room.</small>
    </section>}
          {page.id === 'operations' && <section className="api-card api-context-panel"><div className="api-section-heading"><div><h2>Cause indicators and evidence quality</h2><p>Local sensor indications require valid calibrated evidence. They do not identify a specific gas or prove cleaning.</p></div></div>
         {!targetRoom.cause_indicators?.local_indicators.length && <p className="api-subtle">Cause undetermined. Review the physical sensor evidence below.</p>}
         {[...(targetRoom.cause_indicators?.local_indicators ?? []), ...(targetRoom.cause_indicators?.data_quality ?? [])].map((item) => <div className="api-context-row" key={`${item.kind}-${item.key}`}><div><b>{item.label}</b><small>{item.kind.replaceAll('_', ' ')} · {item.source.replaceAll('_', ' ')} · {item.quality}{item.observed_at ? ` · ${new Date(item.observed_at).toLocaleString()}` : ''}</small></div>{item.interpretation && <small>{item.interpretation}</small>}</div>)}
         {!targetRoom.cause_indicators?.local_indicators.length && !targetRoom.cause_indicators?.data_quality.length && <p className="api-subtle">No current physical cause indicator is available.</p>}
        </section>}      {page.id === 'operations' && <>
      <section className="api-operations-grid" id="persisted-operations">
      {analytics && <p className="api-subtle">Observation denominator: {analytics.summary.observation_records} reading records across {analytics.summary.accepted_telemetry_events} accepted events; {analytics.summary.events_without_observations} events have no observations; event coverage {analytics.summary.events_with_observations}/{analytics.summary.accepted_telemetry_events} ({analytics.summary.event_observation_coverage_percent == null ? "-" : `${analytics.summary.event_observation_coverage_percent}%`}). By source/quality: {analytics.summary.observation_denominators.map((item) => `${item.source_mode}/${item.quality} ${item.record_count}`).join(", ") || "none"}.</p>}
        <section className="api-card api-operations"><div className="api-section-heading"><div><h2>Live alerts</h2><p>Incidents are created only from approved calibrated live sensor evidence.</p></div></div>
          {targetRoom.hygiene_score?.value == null && <p className="api-subtle" role="status">Operational score unavailable. Automatic hygiene alerts and score-based cleaning recovery require fresh calibrated evidence.</p>}
           {incidents.filter((item) => item.washroom_id === targetRoom.washroom_id).map((item) => <div className="api-operation-row" key={item.id}><div><b>{item.title}</b><small>{item.severity} · {item.status} · {item.source_mode.replaceAll('_', ' ')} · {new Date(item.opened_at).toLocaleString()}</small><small>{item.evidence_summary}</small></div>{item.status === 'open' && user.role !== 'viewer' && <button className="button button-secondary" disabled={busy} onClick={() => void updateIncident(item, 'acknowledge')}>Acknowledge</button>}{item.status !== 'resolved' && user.role !== 'viewer' && <button className="button button-secondary" disabled={busy} onClick={() => void updateIncident(item, 'resolve')}>Resolve</button>}</div>)}
          {!incidents.some((item) => item.washroom_id === targetRoom.washroom_id) && <p className="api-subtle">No live incidents for this washroom.</p>}
        </section>
        <section className="api-card api-operations"><div className="api-section-heading"><div><h2>Cleaning tasks</h2><p>Completion records staff-reported work; it is not automatic sensor verification.</p></div></div>
          {['super_admin', 'facility_admin'].includes(user.role) && <form className="api-task-form" onSubmit={(event) => void createCleaningTask(event)}><input aria-label="Cleaning task title" maxLength={160} required placeholder="Create a cleaning task" value={taskTitle} onChange={(event) => setTaskTitle(event.target.value)} /><select aria-label="Assign to maintenance staff" value={assigneeId} onChange={(event) => setAssigneeId(event.target.value)}><option value="">Unassigned</option>{staff.map((member) => <option key={member.id} value={member.id}>{member.display_name}</option>)}</select><select aria-label="Related incident" value={taskIncidentId} onChange={(event) => setTaskIncidentId(event.target.value)}><option value="">No linked incident</option>{incidents.filter((item) => item.washroom_id === targetRoom.washroom_id && item.status !== 'resolved').map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}</select><button className="button button-primary" disabled={busy}>Create</button></form>}
          <label>Task note, cancellation reason, or independent inspection note<input aria-label="Task note" maxLength={2000} value={taskNote} onChange={(event) => setTaskNote(event.target.value)} /></label>
          {tasks.filter((item) => item.washroom_id === targetRoom.washroom_id).map((item) => <div className="api-operation-row" key={item.id}><div><b>{item.title}</b><small>{item.status.replaceAll('_', ' ')}{item.assignee_id ? ` - staff ${item.assignee_id.slice(0, 8)}` : ' - unassigned'}</small><small>Created {new Date(item.created_at).toLocaleString()}</small>{item.events?.map((event) => <small key={event.id}>{event.event_type} - {new Date(event.occurred_at).toLocaleString()}{event.note ? ` - ${event.note}` : ''}</small>)}</div>{item.status === 'assigned' && (['super_admin', 'facility_admin'].includes(user.role) || item.assignee_id === user.id) && <button className="button button-secondary" disabled={busy} onClick={() => void updateTask(item, 'start')}>Start</button>}{item.status === 'in_progress' && (['super_admin', 'facility_admin'].includes(user.role) || item.assignee_id === user.id) && <button className="button button-secondary" disabled={busy} onClick={() => void updateTask(item, 'complete')}>Complete</button>}{item.status === 'completed' && ['super_admin', 'facility_admin'].includes(user.role) && <><button className="button button-secondary" disabled={busy} onClick={() => void confirmCleaning(item, 'confirmed')}>Confirm inspection</button><button className="button button-secondary" disabled={busy} onClick={() => void confirmCleaning(item, 'rework_required')}>Request rework</button></>}{['super_admin', 'facility_admin'].includes(user.role) && ['assigned', 'in_progress'].includes(item.status) && <button className="button button-secondary" disabled={busy} onClick={() => void updateTask(item, 'cancel')}>Cancel</button>}</div>)}
          {!tasks.some((item) => item.washroom_id === targetRoom.washroom_id) && <p className="api-subtle">No cleaning tasks for this washroom.</p>}
           {cleaningRecovery && <div className="api-eri-summary"><h3>Environmental Recovery Indicator (ERI) for this washroom</h3><p>{cleaningRecovery.definition}</p><div className="api-summary-grid"><article className="api-card"><small>Independent confirmations</small><strong>{roomConfirmedCount}</strong></article><article className="api-card"><small>Observed valid recovery</small><strong>{roomRecoveredDurations.length}</strong></article><article className="api-card"><small>Recovery coverage</small><strong>{roomConfirmedCount ? `${Math.round(100 * roomRecoveredDurations.length / roomConfirmedCount)}%` : '-'}</strong></article><article className="api-card"><small>Median recovery time</small><strong>{roomRecoveryMedian == null ? '-' : `${Math.round(roomRecoveryMedian / 60)} min`}</strong></article></div>{roomConfirmations.map((item) => <div className="api-recovery-row" key={item.id}><small>Inspection {item.outcome} · {new Date(item.confirmed_at).toLocaleString()} · {item.recovery_seconds == null ? 'Classified-clean recovery not observed' : `score recovery ${Math.round(item.recovery_seconds / 60)} min`}</small><small>MQ-135 trend: {item.sensor_response_trend?.status ?? 'unknown'} · {item.sensor_response_trend?.pre_sample_count ?? 0} pre / {item.sensor_response_trend?.post_sample_count ?? 0} post samples · {item.sensor_response_trend?.reason ?? 'Trend evidence unavailable.'}</small></div>)}</div>}
        </section>
       </section><details className="sheet"><summary>Research inspections</summary>    {targetRoom && <section className="api-card api-operations" id="persisted-research"><div className="api-section-heading"><div><h2>Independent research inspections</h2><p>Record an observation under a named protocol. Labels are human observations, not sensor readings or pathogen claims.</p></div></div>{['super_admin', 'facility_admin'].includes(user.role) && <form className="api-task-form" onSubmit={(event) => void recordResearchInspection(event)}><label>Protocol version<input name="protocol_version" maxLength={64} required placeholder="Enter the approved protocol version" /></label><label>Inspection time<input name="inspected_at" type="datetime-local" required defaultValue={new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16)} /></label><label>Observed condition<select name="condition_label"><option value="clean">Clean</option><option value="moderate">Moderate</option><option value="dirty">Dirty</option></select></label><label>Blinding status<select name="blinding_status"><option value="unknown">Unknown</option><option value="blinded">Blinded</option><option value="unblinded">Unblinded</option></select></label><label>Inspection note<input name="note" maxLength={2000} /></label><button className="button button-primary" disabled={busy}>Record inspection</button></form>}{researchInspections.filter((item) => item.washroom_id === targetRoom.washroom_id).map((item) => <div className="api-operation-row" key={item.id}><div><b>{item.condition_label}</b><small>{item.protocol_version} - {item.blinding_status} - {new Date(item.inspected_at).toLocaleString()}</small></div></div>)}{!researchInspections.some((item) => item.washroom_id === targetRoom.washroom_id) && <p className="api-subtle">No independent inspections recorded for this washroom.</p>}</section>}</details></>}
    </>}
    </main></div>
}
