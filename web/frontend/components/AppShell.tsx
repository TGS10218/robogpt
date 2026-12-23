import type { ReactNode } from "react";
import Link from "next/link";

import { AppNav, type AppNavCurrent } from "./AppNav";

interface AppShellProps {
  current: AppNavCurrent;
  operatorToken: string;
  viewToken?: string;
  children: ReactNode;
}

function tokenNeededCopy(current: AppNavCurrent, operatorToken: string, viewToken: string): string | null {
  if (current === "settings") {
    return null;
  }
  const needOperator = operatorToken === "";
  const needView = current === "practice" && viewToken === "";
  if (needOperator && needView) {
    return "운영자·조회 토큰이 없습니다.";
  }
  if (needOperator) {
    return "운영자 토큰이 없습니다.";
  }
  if (needView) {
    return "조회 토큰이 없습니다.";
  }
  return null;
}

/**
 * 메뉴와 토큰 안내만. 강제 정지·런타임 중지는 실습 페이지 안에 둔다.
 */
export function AppShell({
  current,
  operatorToken,
  viewToken = "",
  children,
}: AppShellProps) {
  const tokenCopy = tokenNeededCopy(current, operatorToken, viewToken);
  const pageClass = current === "robogpt" ? "page page-gpt" : "page";
  return (
    <div className={pageClass}>
      <AppNav current={current} />
      {tokenCopy !== null ? (
        <p className="banner banner-warn" role="status" data-testid="token-needed">
          {tokenCopy}{" "}
          <Link href="/settings">설정</Link>
          에서 넣으십시오.
        </p>
      ) : null}
      {children}
    </div>
  );
}
