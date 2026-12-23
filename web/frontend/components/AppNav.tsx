import Link from "next/link";

import { APP_VERSION } from "../lib/appVersion";
import { BUILD_IDENTITY } from "../lib/buildIdentity";

export const APP_NAV_ITEMS = [
  { href: "/", label: "RoboGPT", current: "robogpt" },
  { href: "/practice", label: "실습", current: "practice" },
  { href: "/settings", label: "설정", current: "settings" },
] as const;

export type AppNavCurrent = (typeof APP_NAV_ITEMS)[number]["current"];

interface AppNavProps {
  current: AppNavCurrent;
}

/**
 * 주 메뉴. 정지 버튼을 링크 옆에 두지 않는다.
 */
export function AppNav({ current }: AppNavProps) {
  return (
    <nav className="app-nav" aria-label="주 메뉴" data-testid="app-nav">
      <p className="app-nav-brand">
        ROKEY P2
        <span className="app-version" data-testid="app-version" title="앱 버전">
          {APP_VERSION}
        </span>
        <span className="app-build-id" data-testid="app-build-id" title="이 화면을 빌드한 git">
          {BUILD_IDENTITY}
        </span>
      </p>
      <ul>
        {APP_NAV_ITEMS.map((item) => {
          const isCurrent = item.current === current;
          return (
            <li key={item.href}>
              <Link
                href={item.href}
                aria-current={isCurrent ? "page" : undefined}
                data-testid={`nav-${item.current}`}
              >
                {item.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
