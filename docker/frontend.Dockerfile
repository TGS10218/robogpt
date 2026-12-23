# frontend — Next.js standalone (docs/architecture/web-ros.md §2-1, §3, §8.7).
# build context는 저장소 루트. @shared 경로와 web/frontend 상대 배치를 유지한다.
# NEXT_PUBLIC_* 에 토큰·호스트 IP를 굽지 않는다 — 빌드 타임 인라인 + 번들 공개 함정.
FROM node:22-alpine AS build
WORKDIR /app/web/frontend
# package-lock.json은 재현성 근거이므로 커밋한다 (§5 가이드 요점)
COPY web/frontend/package.json web/frontend/package-lock.json ./
RUN npm ci
COPY shared/ /app/shared/
COPY web/frontend/ ./
# git 이 이 컨텍스트에 없다. 화면 식별자만. 토큰을 넣지 않는다.
ARG FRONTEND_BUILD_ID=unknown
ENV FRONTEND_BUILD_ID=$FRONTEND_BUILD_ID
RUN npm run build

FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production
# 컨테이너 내부 0.0.0.0 바인드 필수 (§8.7-5) — localhost 바인드면 published 포트로
# 패킷이 닿지 않는다. 호스트 노출 범위는 compose ports가 127.0.0.1로 좁힌다.
ENV HOSTNAME=0.0.0.0 PORT=3000
COPY --from=build /app/web/frontend/.next/standalone ./
COPY --from=build /app/web/frontend/.next/static ./web/frontend/.next/static
COPY --from=build /app/web/frontend/public ./web/frontend/public
EXPOSE 3000
CMD ["node", "web/frontend/server.js"]
