const OPERATOR_KEY = "rokey.operator-token";
const VIEW_KEY = "rokey.view-token";
const OPERATOR_ON_KEY = "rokey.operator-token-on";
const VIEW_ON_KEY = "rokey.view-token-on";

export interface ControlTokens {
  operatorToken: string;
  viewToken: string;
}

export interface TokenSettings {
  operatorToken: string;
  viewToken: string;
  operatorEnabled: boolean;
  viewEnabled: boolean;
}

function storage(): Storage | null {
  if (typeof window === "undefined") {
    return null;
  }
  return window.localStorage;
}

function readFlag(store: Storage, key: string, token: string): boolean {
  const raw = store.getItem(key);
  if (raw === "0") {
    return false;
  }
  if (raw === "1") {
    return true;
  }
  return token !== "";
}

function migrateSession(store: Storage): void {
  if (typeof window === "undefined") {
    return;
  }
  const session = window.sessionStorage;
  if (store.getItem(OPERATOR_KEY) === null && session.getItem(OPERATOR_KEY) !== null) {
    store.setItem(OPERATOR_KEY, session.getItem(OPERATOR_KEY) ?? "");
  }
  if (store.getItem(VIEW_KEY) === null && session.getItem(VIEW_KEY) !== null) {
    store.setItem(VIEW_KEY, session.getItem(VIEW_KEY) ?? "");
  }
}

export function readTokenSettings(): TokenSettings {
  const store = storage();
  if (store === null) {
    return {
      operatorToken: "",
      viewToken: "",
      operatorEnabled: false,
      viewEnabled: false,
    };
  }
  migrateSession(store);
  const operatorToken = store.getItem(OPERATOR_KEY) ?? "";
  const viewToken = store.getItem(VIEW_KEY) ?? "";
  return {
    operatorToken,
    viewToken,
    operatorEnabled: readFlag(store, OPERATOR_ON_KEY, operatorToken),
    viewEnabled: readFlag(store, VIEW_ON_KEY, viewToken),
  };
}

export function effectiveTokens(settings: TokenSettings): ControlTokens {
  return {
    operatorToken: settings.operatorEnabled ? settings.operatorToken : "",
    viewToken: settings.viewEnabled ? settings.viewToken : "",
  };
}

/** API·WS 가 읽는 값. 토글이 꺼져 있으면 빈 문자열이다. */
export function readStoredTokens(): ControlTokens {
  return effectiveTokens(readTokenSettings());
}

export function storeTokenSettings(settings: TokenSettings): void {
  const store = storage();
  if (store === null) {
    return;
  }
  store.setItem(OPERATOR_KEY, settings.operatorToken);
  store.setItem(VIEW_KEY, settings.viewToken);
  store.setItem(OPERATOR_ON_KEY, settings.operatorEnabled ? "1" : "0");
  store.setItem(VIEW_ON_KEY, settings.viewEnabled ? "1" : "0");
}

export function storeTokens(tokens: ControlTokens): void {
  const current = readTokenSettings();
  storeTokenSettings({
    operatorToken: tokens.operatorToken,
    viewToken: tokens.viewToken,
    operatorEnabled: tokens.operatorToken !== "" ? true : current.operatorEnabled,
    viewEnabled: tokens.viewToken !== "" ? true : current.viewEnabled,
  });
}
