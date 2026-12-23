import { FormEvent } from "react";

import type { TokenSettings } from "../lib/tokens";

interface TokenPanelProps {
  settings: TokenSettings;
  onChange: (settings: TokenSettings) => void;
}

/**
 * 설정 페이지의 토큰. 사용 여부는 토글, 값은 아래 입력칸.
 * 바꿀 때마다 저장한다. 정지 버튼을 여기 넣지 않는다.
 */
export function TokenPanel({ settings, onChange }: TokenPanelProps) {
  const operatorSet = settings.operatorToken !== "";
  const viewSet = settings.viewToken !== "";

  function commit(next: TokenSettings): void {
    onChange(next);
  }

  function submit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    commit(settings);
  }

  return (
    <section className="panel token-panel" data-testid="token-panel">
      <h2>토큰</h2>
      <p className="muted" data-testid="token-summary">
        운영자 {operatorSet ? "저장됨" : "없음"} · 조회 {viewSet ? "저장됨" : "없음"}
      </p>

      <fieldset className="token-toggles" data-testid="token-toggles">
        <legend>사용</legend>
        <label>
          <input
            type="checkbox"
            data-testid="token-operator-on"
            checked={settings.operatorEnabled && operatorSet}
            disabled={!operatorSet}
            onChange={(event) =>
              commit({ ...settings, operatorEnabled: event.target.checked })
            }
          />
          운영자 토큰 사용
        </label>
        <label>
          <input
            type="checkbox"
            data-testid="token-view-on"
            checked={settings.viewEnabled && viewSet}
            disabled={!viewSet}
            onChange={(event) => commit({ ...settings, viewEnabled: event.target.checked })}
          />
          조회 토큰 사용
        </label>
      </fieldset>

      <form className="token-form" onSubmit={submit} data-testid="token-inputs">
        <p className="muted">값은 여기만 넣습니다. 위 토글은 이미 넣은 값을 켜고 끕니다.</p>
        <label>
          운영자 토큰
          <input
            type="password"
            autoComplete="off"
            value={settings.operatorToken}
            data-testid="token-operator"
            onChange={(event) => {
              const operatorToken = event.target.value;
              commit({
                ...settings,
                operatorToken,
                operatorEnabled: operatorToken !== "" ? true : settings.operatorEnabled,
              });
            }}
          />
        </label>
        <label>
          조회 토큰
          <input
            type="password"
            autoComplete="off"
            value={settings.viewToken}
            data-testid="token-view"
            onChange={(event) => {
              const viewToken = event.target.value;
              commit({
                ...settings,
                viewToken,
                viewEnabled: viewToken !== "" ? true : settings.viewEnabled,
              });
            }}
          />
        </label>
      </form>

      <p className="muted">
        이 브라우저에만 둡니다. 번들에 넣지 않고 주소에도 붙이지 않습니다.
      </p>
    </section>
  );
}
