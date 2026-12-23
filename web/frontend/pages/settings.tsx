import { AppShell } from "../components/AppShell";
import { TokenPanel } from "../components/TokenPanel";
import { useOperatorSession } from "../hooks/useOperatorSession";

/**
 * 토큰만. 정지 수단을 이 페이지에 두지 않는다.
 */
export default function SettingsPage() {
  const session = useOperatorSession();
  if (!session.ready) {
    return <p className="page">세션을 읽는 중입니다.</p>;
  }

  return (
    <AppShell current="settings" operatorToken={session.tokens.operatorToken}>
      <header>
        <h1>설정</h1>
        <p>운영자·조회 토큰은 이 브라우저에 저장합니다. 주소에 붙이지 않습니다.</p>
      </header>
      <TokenPanel settings={session.settings} onChange={session.setSettings} />
    </AppShell>
  );
}
