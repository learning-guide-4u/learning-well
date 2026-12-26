/** The shapes the backend sends, written by hand from its API. */

export interface Status {
  version: string;
  llm_key_present: boolean;
  settings_problem: string | null;
  waiting_for_restart: string[];
}

/** The answer to signing in or renewing. */
export interface SessionResponse {
  access_token: string;
  token_type: 'bearer';
  /** Seconds until the session ends. */
  expires_in: number;
}

export interface FieldProblem {
  field: string;
  message: string;
}

export interface ErrorResponse {
  error: {
    code: string;
    message: string;
    fields: FieldProblem[];
    run_id: string | null;
  };
}

export type SettingValue = number | string | string[];

export interface Setting {
  name: string;
  value: SettingValue;
  source: 'default' | 'file' | 'environment' | 'command line';
  applies: 'now' | 'after_restart';
  /** True if the environment or the command line fixes the value. */
  locked: boolean;
  waiting_for_restart: boolean;
}

export interface SettingsResponse {
  settings: Setting[];
}

export type SettingsChanges = Record<string, SettingValue>;
