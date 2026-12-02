export const DASHBOARD_SCENARIOS = [
  'Normal',
  'Moderate',
  'Dirty',
  'Cleaning',
  'Recovery',
  'Sensor Failure',
  'Device Offline',
] as const;

export type DashboardScenario = (typeof DASHBOARD_SCENARIOS)[number];

type ScenarioRoom = {
  name: string;
  score: number;
  status: string;
  task: string;
  sensors?: string;
  update?: string;
};

/** Deterministic preview scenarios operate only on sample-room rows. */
export function applyDashboardScenario<T extends ScenarioRoom>(
  rooms: readonly T[],
  scenario: string,
): T[] {
  return rooms.map((room) => {
    if (room.name === 'North Wing · Level 2' && scenario === 'Moderate') {
      return { ...room, score: 68, status: 'Moderate' };
    }
    if (room.name === 'South Wing · Ground' && scenario === 'Dirty') {
      return { ...room, score: 42, status: 'Dirty', task: 'Incident · #INC-1052' };
    }
    if (room.name === 'North Wing · Level 2' && scenario === 'Cleaning') {
      return { ...room, score: 72, status: 'Cleaning', task: 'Cleaning in progress' };
    }
    if (room.name === 'South Wing · Ground' && scenario === 'Recovery') {
      return { ...room, score: 62, status: 'Moderate', task: 'Response observed' };
    }
    if (room.name === 'North Wing · Level 2' && scenario === 'Sensor Failure') {
      return { ...room, score: 0, status: 'Unknown', sensors: '1 / 3', update: 'Sensor issue' };
    }
    if (room.name === 'West Lobby' && scenario === 'Device Offline') {
      return { ...room, score: 0, status: 'Offline', sensors: '0 / 3', update: '18 min ago' };
    }
    return { ...room };
  });
}

/** Physical USB is never offered in deterministic simulation mode. */
export function canConnectPhysicalHardware(dataMode: string) {
  return dataMode !== 'simulation';
}
