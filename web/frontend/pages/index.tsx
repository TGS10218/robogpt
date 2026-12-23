import { AppShell } from "../components/AppShell";
import { RoboGptWorkspace } from "../components/RoboGptWorkspace";
import { useOperatorSession } from "../hooks/useOperatorSession";

/**
 * RoboGPT 대화형 로봇 제어. POST /api/dialog/turns `{text}` 만.
 * 웹이 /api/chat/agent 를 발명하지 않는다. 허용된 동작은 서버가 실행한다.
 * 왼쪽은 /stream MJPEG, 오른쪽은 대화. 음성은 브라우저 STT/TTS 다.
 */
export default function RoboGptPage() {
  const session = useOperatorSession();
  if (!session.ready) {
    return <p className="page">세션을 읽는 중입니다.</p>;
  }

  return (
    <AppShell
      current="robogpt"
      operatorToken={session.tokens.operatorToken}
      viewToken={session.tokens.viewToken}
    >
      <RoboGptWorkspace
        operatorToken={session.tokens.operatorToken}
        robot={session.robot}
        runtime={session.runtime}
        detections={session.detections}
        grasp={session.telemetry.telemetry?.grasp}
        wsState={session.telemetry.state}
        lastRevision={session.telemetry.lastRevision}
      />
    </AppShell>
  );
}
