# 시스템 구성도

상태: v0.9 보완 · 2026-12-08

VLM 기반 영상 관제 솔루션의 구성요소, 데이터 흐름, 포트를 정리한다.

## 1. 구성도

<img src="media/image3.png" style="width:6.875in;height:4.82994in" />

실선은 구현된 서비스, 점선은 예정 서비스다. 영상 경로(왼쪽 위 → 아래)는 상시 동작하고, backend 이후 경로는 이벤트 단위로 동작한다.

## 2. 구성요소

<table>
<colgroup>
<col style="width: 16%" />
<col style="width: 38%" />
<col style="width: 23%" />
<col style="width: 11%" />
<col style="width: 9%" />
</colgroup>
<thead>
<tr class="header">
<th><p>서비스</p>
<p>(Compose 이름)</p></th>
<th>역할</th>
<th>기술</th>
<th>담당 파트</th>
<th>상태</th>
</tr>
<tr class="odd">
<th>mediamtx (수집·송출)</th>
<th>수집(팀 GPU 서버): 가상 카메라 송출(공개 데이터셋 영상 반복), 테스트 카메라(cam2) 직접 수신, 엔진에 RTSP 공급, 순환 녹화·구간 재생(Playback API는 mediamtx.yml에서 playback: yes 필요. 녹화 중 구간 조회 가능, 반영 지연 1초 이하, 11/29 확인). 송출(app-server): 수집 MediaMTX에서 WireGuard 터널로 끌어와(sourceOnDemand) 브라우저에 WebRTC로 송출. 경로 이름은 둘 다 camera_id (인프라 구성도 v0.9 보완 3.1·3.2)</th>
<th>MediaMTX, FFmpeg (dockisig/mediamtx-cam1:1.1.0)</th>
<th>infra</th>
<th>구현됨</th>
</tr>
<tr class="header">
<th>gst-engine</th>
<th>RTSP 수신, 프레임별 NTP 타임스탬프, 사람 탐지·추적, ROI 판정, MQTT 발행. 카메라 1대당 1개(cam1·cam2). AWS 배포 때도 팀 GPU 서버(AWS 밖)에서 실행</th>
<th>Python 3.12, GStreamer 1.24, YOLO26s, ByteTrack</th>
<th>engine</th>
<th>수신부 구현됨</th>
</tr>
<tr class="odd">
<th>mosquitto</th>
<th>엔진 → backend 메시지 중계. AWS는 app-server에서 실행하고 엔진은 WireGuard 터널 안(10.8.0.1:8883)으로 접속</th>
<th>Eclipse Mosquitto 2.x</th>
<th>infra</th>
<th>예정</th>
</tr>
<tr class="header">
<th>backend</th>
<th>MQTT 구독·저장(이벤트 단위, 사건 묶음 없음), 이벤트별 우선순위 계산, REST API, SSE(S-01 알림, S-02 대시보드 실시간 검출: MQTT detections를 저장과 따로 카메라별 최신 track_id·bbox로 전달), 이벤트 생성 즉시 관제 요원 알림, VLM 유형별 호출(즉시 판정은 모든 이벤트, 구간 판정은 배회·쓰러짐 이벤트, 출동 확정된 침입·이탈 이벤트의 인상착의), 관제 요원이 고른 이벤트(1개 이상)의 출동 확정 후 출동 요원 자동 배치·푸시 알림 발송, 처리 완료 수신, 이벤트 클립 S3 업로드(이벤트 end 후)와 근거 프레임·클립 presigned URL 발급 (API 설계서 v0.7 8장·7.4, DB 설계서 v0.7)</th>
<th>Python, FastAPI, aiomqtt, SSE</th>
<th>backend</th>
<th>예정</th>
</tr>
<tr class="odd">
<th>DB</th>
<th>카메라·ROI 설정·엔진 상태, 검출 프레임, 이벤트·VLM 판정, 관제 라벨(이벤트별 실제 사람·오탐 기록), 요원(출동 요원 푸시 토큰 포함), 출동(dispatches) 저장 (DB 설계서 v0.7. 검출 프레임 보관 기간은 미정)</th>
<th>PostgreSQL (AWS는 RDS 단일 AZ·자동 백업 7일, 프라이빗 서브넷)</th>
<th>backend</th>
<th>예정</th>
</tr>
<tr class="header">
<th>vlm</th>
<th>backend가 유형별로 요청한 이벤트를 단계별로 판정: 즉시 판정(모든 이벤트, 근거 프레임 1장, 사람 여부), 구간 판정(배회·쓰러짐 이벤트, 시간순 프레임: 상황 설명·출동 권고, 행동·오탐 의심·인상착의, 쓰러짐은 실제 쓰러짐 검증), 출동 시 인상착의(출동 확정된 침입·이탈 이벤트). 출동 결정은 관제 요원 (VLM 입출력 명세 v0.8). AWS 배포 때도 팀 GPU 서버에서 실행하고 backend는 WireGuard 터널로 호출. 구간 판정 영상은 같은 서버의 수집 MediaMTX에서 Playback으로 직접 받음(12/07)</th>
<th>추후 확정</th>
<th>vlm</th>
<th>예정</th>
</tr>
<tr class="odd">
<th>web (Nginx)</th>
<th>실시간 대시보드(WebRTC 영상 위에 S-02로 받은 사람 bbox를 ROI 진입 전부터 표시, 12/08), 이벤트 목록·상세 페이지(같은 카메라의 겹친 이벤트 묶음 표시, 관제 요원이 이벤트를 골라 출동 결정, 이벤트별 관제 라벨 입력은 선택), 라벨 미입력 대상 일괄 입력 화면(일과 중 사용, 12/03 멘토 컨펌). 출동 요원 화면은 모바일 앱으로 분리(12/05 멘토링)</th>
<th>추후 확정</th>
<th>web</th>
<th>예정</th>
</tr>
<tr class="header">
<th>mobile app</th>
<th>출동 요원 앱. 출동 알림 푸시 수신(dispatch.sent), 앱 안 SSE로 상세·인상착의 갱신, 처리 완료 보고(D-04), 기기 토큰 등록(P-01). 일정이 부족하면 SSE를 먼저 구현하고 푸시는 나중에 붙임 (12/05 멘토링, API 설계서 v0.7 8.1)</th>
<th>추후 확정 (푸시 서비스 FCM 등 추후 확정)</th>
<th>web</th>
<th>예정</th>
</tr>
<tr class="odd">
<th>snapshot-uploader</th>
<th>엔진이 SNAPSHOT_DIR에 저장한 근거 프레임을 S3 snapshots/{camera_id}/{event_id}.jpg에 업로드(웹 표시용, 엔진 코드 변경 없음). 팀 GPU 서버에서 실행 (인프라 구성도 v0.9 보완 3.2 #9, 12/08)</th>
<th>추후 확정</th>
<th>infra</th>
<th>예정</th>
</tr>
<tr class="header">
<th>wireguard</th>
<th>팀 GPU 서버 ↔︎ app-server VPN 터널. 팀 GPU 서버가 먼저 접속하고, MQTT(#4~#6)·영상 중계(#3)·Playback(#7)·backend → vlm 호출(#8)이 이 안으로 지나감. app-server의 51820/udp만 인터넷에 공개 (인프라 구성도 v0.9 보완 3.2 #1)</th>
<th>WireGuard (app-server 서버, 팀 GPU 서버 클라이언트)</th>
<th>infra</th>
<th>예정</th>
</tr>
</thead>
<tbody>
</tbody>
</table>

## 3. 데이터 흐름

<img src="media/image1.png" style="width:6.56146in;height:8.40753in" />

번호는 아래 표의 \# 열과 같다. 점선 화살표는 응답이나 역방향 설정(config/roi)이다.

| \# | 출발 | 도착 | 프로토콜·포트 | 내용 | 실행 시점 |
|---|---|---|---|---|---|
| 1 | 가상 카메라(주간·IR) | mediamtx | RTSP | 공개 데이터셋 영상을 1배속 반복 송출 (MediaMTX 안 ffmpeg, 영상 스트림 명세서 v0.6). | 상시 |
| 2 | mediamtx | gst-engine | RTSP :8554 (TCP) | rtsp://mediamtx:8554/cam1 (AWS도 같은 주소: 팀 GPU 서버 안 수집 MediaMTX, 읽기 계정 필요), latency 200ms | 상시 |
| 3 | mediamtx (송출) | 브라우저 | WebRTC :8889 (AWS는 Nginx 443 경유) + 8189/udp | 실시간 원본 영상 (분석 파이프라인과 독립). AWS는 송출 MediaMTX가 수집 MediaMTX에서 WireGuard 터널(RTSP 8554)로 끌어와 송출(sourceOnDemand) | 상시 |
| 4 | gst-engine | mosquitto | MQTT :1883 (AWS :8883, TLS) | cctv/{camera_id}/detections · events · status 발행 (AWS: 팀 GPU 서버 → app-server 터널 주소 10.8.0.1:8883, WireGuard 터널 안, 자체 CA TLS·장비별 계정) | 상시 |
| 5 | mosquitto | backend | MQTT :1883 (AWS :8883, TLS) | cctv/+/detections · events · status 구독 (events·status QoS 1, detections QoS 0, MQTT 규격서 v0.9 2.2), DB 저장(이벤트 단위, 사건 묶음 없음, DB 설계서 v0.7 3.1) | 상시 |
| 6 | backend | gst-engine | MQTT :1883 (AWS :8883, TLS) | cctv/{camera_id}/config/roi (선택) | ROI 변경 시 |
| 7 | backend | mediamtx (수집) | Playback API :9996 (HTTP, AWS는 WireGuard 터널 안) | entered_at − 10초 ~ (ended_at 또는 started_at) + 10초 구간 mp4 요청(재생용). VLM 구간 판정용(배회·쓰러짐)은 이벤트 단위 max(entered_at − 10초, started_at − 30초) ~ started_at + N초(기본 3초). /list로 녹화 끝을 확인한 뒤 /get. VLM 구간 판정 영상은 backend가 /list로 반영만 확인하고 VLM이 같은 서버의 수집 MediaMTX에서 직접 /get(12/07) (MQTT 규격서 v0.9 3.2, VLM 입출력 명세 v0.8 2장, API 설계서 v0.7 10.3) | 이벤트마다 |
| 8 | backend | vlm | HTTP (포트 8000). AWS는 WireGuard 터널 안 (인프라 구성도 v0.9 보완 3.2 \#3) | 유형별 호출: 즉시 판정(모든 이벤트, snapshot → 사람 여부), 구간 판정(배회·쓰러짐 이벤트, 이벤트 구간 프레임 → 상황 설명·출동 권고, 행동·오탐 의심·인상착의, 쓰러짐은 실제 쓰러짐 검증, 재판단은 기본 끔), 출동 시 인상착의(출동 확정된 침입·이탈 이벤트, 출동당 1회). 결과는 HTTP 응답 (VLM 입출력 명세 v0.8 2~4장). 구간 영상은 VLM이 수집 MediaMTX에서 Playback으로 직접 받고(12/07), 근거 프레임은 같은 서버라 로컬로 읽는다(로컬 개발은 공유 볼륨). 웹 표시용 근거 프레임은 snapshot-uploader가 S3에 올린다(#13, 12/08) (VLM 입출력 명세 v0.8 7장, 인프라 구성도 v0.9 보완 3.2 \#3·#4·#9) | 즉시 판정은 모든 이벤트의 start 저장 직후, 구간 판정은 배회·쓰러짐 이벤트의 started_at + N초(기본 3초) 녹화 후, 인상착의는 출동 확정 시 (VLM 입출력 명세 v0.8 2장) |
| 9 | backend | 브라우저 | SSE · REST (443) | 대시보드 실시간 검출(S-02, API 설계서 4.1), 이벤트 알림(S-01, 생성 즉시, 같은 카메라의 겹친 이벤트는 관제 웹이 묶어 표시)·조회, VLM 결과(단계별 갱신, 이벤트별 우선순위), 관제 요원의 출동 확정(여러 이벤트를 한 번에, D-01)·출동 안 함(D-02), 관제 라벨 저장·미입력 조회(L-01·L-02) | 이벤트마다(S-02는 검출 프레임마다, 초기 초당 5회) |
| 10 | 브라우저 | 구간 영상 (S3 이벤트 클립 presigned URL, 업로드 전에는 Playback API를 backend·Nginx 프록시 경유) | HTTPS | 구간 영상 재생 + ts 기준 bbox 표시. 이벤트가 끝나면 backend가 재생 구간을 S3 clips/에 올림(7일, 12/08 채택, 인프라 구성도 v0.9 보완 3.2 \#8). 근거 프레임도 S3 presigned URL로 표시(API E-02) | 사용자 요청 시 |
| 11 | backend | 출동 요원 모바일 앱 | 푸시(출동 알림) · SSE · REST (443) | 배치된 출동 요원 앱에 출동 알림 푸시(dispatch.sent, dispatch_id만), 앱 안 SSE로 인상착의 갱신(dispatch.appearance_updated), 출동 요원의 처리 완료 보고(D-04), 기기 토큰 등록(P-01). 일정이 부족하면 SSE 먼저, 푸시는 나중 (12/05 멘토링) | 관제 요원이 이벤트를 골라 출동을 확정하고 백엔드가 출동 요원을 자동 배치한 때 (API 설계서 v0.7 8장) |
| 12 | 테스트 카메라(cam2) | mediamtx (수집) | RTSP 554, 경로 /h264(12/08 확인), 실습실 LAN. 기종 IPC-DM5A1-W, 스트림 설정은 영상 스트림 명세서 v0.6 4.1 | 오탐이 어디서 생기는지 확인하는 실제 스트리밍 영상. 수집 MediaMTX가 인터넷을 거치지 않고 카메라에서 직접 받아 엔진 입력(#2)·녹화·송출에 같은 경로(cam2)로 씀 (relay 삭제, 인프라 구성도 v0.9 보완 3.2 \#11) | 상시 (카메라 설치 후) |
| 13 | snapshot-uploader | S3 | HTTPS | 근거 프레임(snapshots/{camera_id}/{event_id}.jpg) 업로드. 키는 snapshots/\* PutObject만, 보관 cam1 7일·cam2 30일. 웹은 backend가 주는 presigned URL로 표시 (인프라 구성도 v0.9 보완 3.2 \#9·3.4) | 이벤트 start마다 |

브라우저는 엔진·MQTT에 직접 붙지 않는다. 영상은 mediamtx(WebRTC), 이벤트와 실시간 검출 박스는 backend(S-01·S-02 SSE, API)로만 받는다. 대시보드는 WebRTC 영상과 S-02 박스를 겹쳐 그리고, 두 경로의 화면 지연 차이는 실측해 보정한다(API 설계서 4.1). 모든 메시지의 ts는 송출측 NTP 시각(epoch ms, UTC)이 기준이며(연결 직후 1~3초는 수신 시각으로 대신 채우고 ts_source = recv로 표시), 녹화 구간과 탐지 결과를 이 값으로 맞춘다. 녹화본과 같은 시간축인지는 12/01 시간 동기화 1차에서 확인하고, 실패하면 구간 재생 bbox는 녹화본 재추론으로 만든다 (B안, MQTT 규격서 v0.9 6.2 \#1, 영상 스트림 명세서 6.1절). B안이어도 녹화본이 팀 GPU 서버에 있어 별도 전달 경로가 필요 없다. Playback API(9996)는 인터넷에 열지 않고 WireGuard 터널 안에서만 쓴다 (인프라 구성도 v0.9 보완 6장 \#8). 테스트 카메라(cam2)는 카메라 시계가 ts 기준이므로 수집 MediaMTX를 거친 녹화본과 같은 시간축인지 따로 확인한다 (MQTT 규격서 v0.9 6.2 \#9).

## 4. 포트

<img src="media/image2.png" style="width:6.69792in;height:5.02774in" />

공개 범위는 AWS 보안 그룹 기준이고, 괄호 안 화살표는 접속 방향(접속하는 쪽 → 받는 쪽)이다. 로컬 개발에서는 compose.yaml이 mediamtx 포트를 모두 PC에 열어 둔다. AWS에서는 mediamtx(송출)·mosquitto·backend·web(Nginx)·WireGuard가 app-server, DB는 RDS(단일 AZ, 프라이빗 서브넷), mediamtx(수집)·gst-engine·vlm·snapshot-uploader가 팀 GPU 서버(AWS 밖)에서 실행된다. gpu-server(g6.xlarge)는 넘치는 작업·시연 예비용으로 필요할 때만 켠다 (인프라 구성도 v0.9 보완 3.1).

| 서비스 | 포트 | 용도 | 외부 공개 (AWS) | 상태 |
|---|---|---|---|---|
| mediamtx | 8554/tcp | RTSP (엔진, VLC) | 닫음 (수집 MediaMTX 안에서 엔진이 받고, 송출 MediaMTX는 WireGuard 터널로 중계. 예비 gpu-server는 gpu-sg만) | 구현됨 |
| mediamtx | 8889/tcp | WebRTC 시그널링 | Nginx 443 경유 (예상) | 구현됨 |
| mediamtx | 8189/udp | WebRTC ICE 미디어 (AWS 배포 시 MediaMTX에 app-server 공인 IP(Elastic IP) 설정 확인) | 공개 | 구현됨 |
| mediamtx | 8888/tcp | HLS | 미사용 | 구현됨 |
| mediamtx | 9997/tcp | Control API | 내부만 | 설정에 따라 |
| mediamtx | 9996/tcp | Playback API (녹화 구간 재생) | 닫음 (WireGuard 터널 안에서만, 재생은 backend 프록시 경유) | 설정에 따라 |
| gst-engine | 없음 | 발행만 함 | \- | 수신부 구현됨 |
| mosquitto | 1883/tcp (로컬) · 8883/tcp (AWS) | MQTT | 인터넷에 열지 않음 (팀 GPU 서버는 터널 안 10.8.0.1:8883, 예비 gpu-server는 gpu-sg만). AWS는 8883만 쓰고 TLS(자체 CA) + 장비별 계정·ACL, 1883은 열지 않음 | 예정 |
| web (Nginx) | 80, 443/tcp | 대시보드, API·SSE 프록시(관제 웹·출동 요원 앱) | 공개 | 예정 |
| backend | 추후 확정 (FastAPI) | API·SSE | 내부만 (Nginx가 프록시) | 예정 |
| vlm | 8000 (11/27 회의 확인) | VLM 판정 (HTTP, backend가 호출) | WireGuard 터널 안 (backend → 팀 GPU 서버, 예비 gpu-server는 VPC 내부) | 예정 |
| wireguard | 51820/udp | VPN 터널 (팀 GPU 서버가 먼저 접속. MQTT·영상 중계·Playback·vlm 호출이 이 안으로 지나감) | 공개 0.0.0.0/0 (등록된 키가 아니면 응답하지 않음, 실습실 공인 IP가 바뀌어도 수정 불필요, 12/08) | 예정 |
| (운영) | 22/tcp | SSH | 팀 IP만 | \- |

서비스 이름·포트가 바뀌면 저장소 README의 "서비스 · 포트" 표를 먼저 고치고 이 문서를 맞춘다.

## 5. 변경 이력

| **날짜** | **버전** | **내용** |
|---|---|---|
| 2026-11-25 | v0.3 | 초안 (구성요소, 데이터 흐름, 포트) |
| 2026-11-26 | v0.4 | 공개 데이터셋 전용 반영(2장 mediamtx, 3장 흐름 \#1: 실제 카메라 연동 범위 제외). 출동 결정은 관제 요원, 출동 요원은 backend 자동 배치, 모바일 웹 SSE 알림·처리 완료 보고 반영(2장 backend·web, 3장 \#9·#11). VLM 행과 흐름 \#8을 VLM 입출력 명세 v0.4에 맞춤(출동 권고, HTTP 응답, 호출 시점 합의 필요). DB 행을 DB 설계서 v0.4에 맞춤. 12/01 실패 시 B안 추가. 4장 포트 표에서 backend와 vlm 행 분리(vlm은 서버 간 내부 app → gpu), Nginx에 모바일 웹 추가. 그림 3개를 v0.4 기준으로 다시 그림. 구성도: 카메라 소스(IR RTSP 카메라 삭제, 공개 데이터셋 영상), 구간 재생 화살표(mediamtx → web 직접이 아니라 backend·Nginx 프록시 경유), 모바일(모바일 웹, SSE·REST 443, 처리 완료 보고 양방향), vlm(2차 판정·출동 권고). 시퀀스: 7·10 화살표를 backend 경유로 바로잡고(v0.3 오류), 출동 결정·처리 완료 보고 추가, 6은 ROI 변경 시로 표시. 포트: vlm을 서버 간 내부로 이동, Nginx에 모바일 웹 추가 |
| 2026-11-27 | v0.5 | AWS 서버 배치(app-server·gpu-server) 명시. 인프라 구성도 v0.4에 맞춤(vlm 포트 8000 제안, WebRTC 시그널링 443 경유, S3·근거 프레임·B안 경로). 그림 3개 수정 |
| 2026-11-30 | v0.6 | VLM 적용 방향 변경(멘토 컨펌) 반영: 2장 mediamtx(playback: yes, 11/29 확인)·backend·vlm·DB 행, 3장 흐름 \#7(구간 판정용 구간, /list 확인)·#8(선별 호출·단계·호출 시점, N 기본 3초)·#9(생성 즉시 알림)·#11(인상착의 갱신), 참조 버전 갱신. 그림 2개 수정: 시퀀스 다시 그림(생성 즉시 알림 → 즉시 판정 → started_at + N초 후 구간 영상(/list → /get)·구간 판정 → 출동 결정 → 인상착의 갱신), 구성도 문구 수정(vlm 선별 판정, mediamtx playback: yes, backend VLM 선별 호출, 모바일 웹 인상착의, \#8 선별된 이벤트만). 포트 그림은 변경 없음 |
| 2026-12-02 | v0.7 | 배포 구성 변경(클라우드 사용계획서 1.3·인프라 구성도 v0.7) 반영: gst-engine·vlm은 AWS 배포 때도 팀 GPU 서버(AWS 밖)에서 실행, backend → vlm은 WireGuard 터널, gpu-server는 넘치는 작업·시연 예비. 오탐 확인용 실습실 테스트 카메라(cam2) 추가. 2장 mediamtx·gst-engine·vlm 행 수정, cam2 relay·wireguard 행 추가. 3장 \#1(실제 카메라 범위 제외 문구 삭제)·#2·#4·#8 수정, \#12·#13 추가, B안·cam2 시간축 문단 갱신. 4장 도입부·8554·mosquitto·vlm 수정, wireguard 행 추가. 참조 버전 갱신(인프라 구성도 v0.7, MQTT 규격서 v0.8). 구성도·포트 그림 수정, 시퀀스 그림은 변경 없음 |
| 2026-12-03 | v0.8 | 사건(incident) 단위 채택(DB 설계서 v0.6·VLM 입출력 명세 v0.6) 반영: 2장 backend(사건 묶음·우선순위, 구간 판정은 사건별)·DB·vlm(대상별 행동·오탐 의심)·web(사건 목록·상세) 행, 3장 \#5(사건 묶음)·#7(VLM 구간을 사건 단위 C안으로)·#8(사건별 구간 판정, targets\[\], retry·new_target, 인상착의는 없는 대상만)·#9(사건 카드)·#11(사건 출동)·#12(테스트 카메라 기종 IPC-DM5A1-W, RTSP 기본 554). 참조 버전 갱신(API v0.6, DB v0.6, VLM 입출력 v0.6, MQTT v0.8, 영상 스트림 v0.5). 그림 3개는 이번에 고치지 않음(시퀀스의 이벤트 단위 표기는 다음 판에서 사건 단위로 수정 필요). 관제 라벨 반영: 2장 DB 행(관제 라벨)·web 행(라벨 입력은 선택, 미입력 대상 일괄 입력 화면, 12/03 멘토 컨펌), 3장 \#9(L-01·L-02) |
| 2026-12-06 | v0.9 | 12/05 2회차 멘토링 반영(윤수연): 2장 backend(사건 묶음 삭제, 이벤트별 우선순위, VLM 유형별 호출, 여러 이벤트를 한 번에 출동, 푸시 발송)·DB(dispatches, 출동 요원 푸시 토큰)·vlm(유형별 호출, 쓰러짐 검증)·web(이벤트 목록·묶음 표시) 행 수정, 출동 요원 모바일 앱 행 추가. 3장 \#5·#7·#8·#9·#11 수정(이벤트 단위, 모바일 앱 푸시). 4장 Nginx 용도. 인프라 항목(mediamtx 2개, cam2 relay 삭제, S3, 포트)은 멘토 컨펌 후 반영. 그림 3개는 다음 판에서 이벤트 단위·모바일 앱으로 수정 필요 |
| 2026-12-08 | v0.9 보완 | 인프라 구성도 v0.9 보완 반영(윤수연): 2장 mediamtx를 수집(팀 GPU 서버)·송출(app-server)로 설명, cam2 relay 행을 snapshot-uploader로 교체, mosquitto·vlm·wireguard 행(터널 안 MQTT·Playback·영상 중계), backend 기술(FastAPI)·DB(PostgreSQL, RDS Multi-AZ). 3장 \#2(엔진은 같은 서버 수집 MediaMTX), \#3(송출 MediaMTX 터널 중계), \#4(터널 10.8.0.1:8883), \#7(Playback 터널, VLM 직접 /get), \#8(구간 영상 직접 수신, 근거 프레임 S3), \#10(이벤트 클립 S3 7일), \#12(수집 MediaMTX가 cam2 직접 수신), \#13을 snapshot-uploader → S3로 교체, B안·cam2 시간축 문단. 4장 도입부·8554·9996·mosquitto·backend·vlm·wireguard(51820 전체 공개) 수정. 참조 버전 갱신(VLM 입출력 명세 v0.8). 그림 3개(구성도·시퀀스·포트)를 새 구조로 다시 그림. RDS를 단일 AZ·자동 백업 7일로 변경(12/08 강사 의견·멘토 동의, 2장 DB 행·4장 도입부·그림 1). 12/08 강찬식 개정 요청 반영: 2장 backend·web 행과 3장 \#9·도입부에 S-02 실시간 검출 SSE(대시보드 bbox) 경로 추가. 그림의 SSE 화살표에는 S-01·S-02를 함께 표기. 12/09: cam2 RTSP 경로 /h264 확인 반영(3장 \#12) |
