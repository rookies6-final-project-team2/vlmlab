**<u>클라우드 사용계획서</u>**

| 프로젝트명    | VLM 기반 영상 관제 솔루션                              |
|---------------|--------------------------------------------------------|
| 프로젝트 팀명 | 2조 AIVIS (멘토: 이소향)                               |
| 프로젝트 팀장 | 윤수연                                                 |
| 프로젝트 팀원 | 강찬식, 김지우, 서다영, 이주혁, 장지웅, 전승호, 정성재 |

<img src="media/image2.jpg" style="width:2.71694in;height:1.53896in" />

**제/개정 이력**

| **버젼/릴리스** | **작성일자** | **작성자** | **개요**                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
|-----------------|--------------|------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| 1.0             | 2026.11.24   | 서다영     | 클라우드 사용계획서 초안 작성                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| 1.1             | 2026.11.27   | 서다영     | AWS GPU 서버 제외(팀 GPU 서버 사용)와 비용 재계산(약 42.7만 → 13.8만원), 2.4 선정 근거 추가, 구성도와 본문을 시스템 구성도 v0.5·인프라 구성도 v0.4에 맞춤, 팀 GPU 서버 22시 전원 차단 조건 반영                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| 1.2             | 2026.11.30   | 서다영     | 팀 GPU 서버를 주로 쓰고 AWS GPU(g6.xlarge)는 넘치는 작업·시연 예비용으로 단기 사용(58H)하도록 변경, 비용 재계산(약 13.8만 → 26.0만원), 2.2 알림 흐름을 11/29 회의 결정에 맞춤, 팀 GPU 서버 전원 차단 시각을 18시로 변경                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| 1.3             | 2026.12.01   | 서다영     | 중간 배포 테스트 7일(12/10·12/11·12/14~12/18)을 추가해 사용 기간을 12/10부터로 변경하고 비용 재계산(약 26.0만 → 28.1만원, 환율을 11/30 종가 1,324.8원으로 갱신), 2.2·2.4에 CI/CD 배포 경로 추가, 1.4·2.2·2.3을 11/29 결정(즉시 알림, VLM 즉시·구간 판정)에 맞춤, 보안 그룹을 WireGuard(51820/udp) 기준으로 정정, 자동 중지를 18:00으로 맞춤, 2.1 Service 수를 7개로 정정하고 비용 표에 EventBridge 추가, 예외 조항 시간(135H → 144H)·비교 금액·S3 접근 방식 정정, 2.2·2.3에 오탐 확인용 테스트 카메라(cam2) 경로 추가(비용 변동 없음)                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| 1.4             | 2026.12.03   | 윤수연     | 사건(incident) 단위 채택 반영: 1.4 배경에 테스트 카메라 영상·사건 묶음·사건 단위 출동 결정, 2.2 알림 흐름(사건 카드, 즉시 판정은 이벤트별·구간 판정은 사건별, 모바일은 출동 결정 뒤), 2.3 팀 GPU 서버 용도(출동 시 인상착의, 테스트 카메라 기종 IPC-DM5A1-W). 비용 변동 없음                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| 1.5             | 2026.12.07   | 서다영     | 인프라 구성도 v0.9(12/05 멘토 피드백)와 12/06 갱신 문서 반영: 영상 수집·녹화를 팀 GPU 서버로 옮기고 app-server MediaMTX는 웹 송출 전용으로 변경, DB를 RDS Multi-AZ(프라이빗 서브넷 2개)로 분리, 보안(db-sg·NACL·서비스 인증)·백업(RDS 자동 백업·EBS 스냅샷·이벤트 클립 S3)·모니터링(CloudWatch 알람·SNS) 추가, 사건 단위를 이벤트 단위·출동 요원 모바일 앱으로 수정(1.4·2.2·2.3), 2.3에 RDS 행·2.4에 DB·보안 행 추가, 실습실 아웃바운드 전제에서 8554 삭제, 비용 재계산(약 28.1만 → 28.0만원: 인터넷 송신 420 → 220GB, RDS·EBS 스냅샷 추가)                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| 1.6             | 2026.12.08   | 서다영     | 인프라 구성도 v0.9 보완(12/08 팀 확인) 반영: 실습실 → AWS는 WireGuard(51820/udp, 0.0.0.0/0)만 열고 MQTT(8883, 자체 CA TLS)도 VPN 터널 안으로 변경(2.2·2.3·2.4), 접속 대안을 443/udp → wstunnel → Tailscale로 정리(MQTT WebSocket 제외), VLM 구간 판정 영상은 VLM이 수집 MediaMTX에서 직접 읽음(2.2), 근거 프레임을 S3(snapshots/, 7일, cam2는 라벨 입력용으로 30일)에 올려 웹에 표시하고 업로드 키는 snapshots/\* PutObject만 허용(2.2·2.3·2.4), backend FastAPI·DB PostgreSQL 확정 반영(2.3·2.4), 중간 배포 테스트 1차에 MQTT 터널 접속 확인 추가. 비용 변동 없음. 12/08 보완(윤수연): DB 이중화 제외(강사 의견·멘토 동의)로 RDS를 단일 AZ·자동 백업 7일로 변경하고 Multi-AZ는 운영 시 적용 방안으로만 기록(2.2·2.3·2.4), 비용 재계산(약 28.0만 → 25.9만원: RDS 인스턴스·스토리지 단가 절반). 12/09: 실습실 51820/udp·443/udp·22/tcp 아웃바운드 통과(서다영 확인), 1차 테스트에 실습실 브라우저 WebRTC 재생(8189/udp) 확인 추가(2.4). 비용 변동 없음 |
| 1.7 | 2026.12.17 | 서다영 | 카메라 구성 변경 반영: 가상 카메라 cam1·cam2(공개 데이터셋 반복 송출)와 교육장 실제 카메라 cam3·cam4(1.4·2.2·2.3), 팀 GPU 서버에 RTX 4060 Ti 16GB 추가(12/14, 엔진 전용)와 엔진 컨테이너 1개가 cam1\~cam4 처리(1.4·2.3·2.4), SSH 22 대신 SSM Session Manager 접속과 app-sg 80·443 출발지 106.240.75.208/28(2.3), 팀 GPU 서버 WireGuard 앱(2.3), 중간 배포 테스트 1차(12/14)·2차(12/16) 완료 기록(2.4), 근거 프레임 30일 보관 대상을 cam2에서 cam3·cam4로 변경(2.2·2.3·2.4). 비용 변동 없음 |
|                 |              |            |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
|                 |              |            |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |

**목 차**

[**1.**](#_Toc70515291) **개요 4**

[<span class="smallcaps">1.1.</span>](#목적) <span class="smallcaps">목적 4</span>

[<span class="smallcaps">1.2.</span>](#시스템명) <span class="smallcaps">시스템명 4</span>

[<span class="smallcaps">1.3.</span>](#사용기간) <span class="smallcaps">사용기간 4</span>

[<span class="smallcaps">1.4.</span>](#배경-및-목적) <span class="smallcaps">배경 및 목적 4</span>

[**2.**](#_Toc70515296) **클라우드 구성 5**

[<span class="smallcaps">2.1.</span>](#기본-사항) <span class="smallcaps">기본 사항 5</span>

[<span class="smallcaps">2.2.</span> AWS Architecture](#_pqydwjkqlhr1) <span class="smallcaps">5</span>

[<span class="smallcaps">2.3.</span>](#구성-내용) <span class="smallcaps">구성 내용 5</span>

[<span class="smallcaps">2.4.</span>](#_heading=h.selectbasis) <span class="smallcaps">선정 근거 6</span>

[<span class="smallcaps">2.5.</span>](#예상-비용) <span class="smallcaps">예상 비용 8</span>

1.  **개요**

## 목적

> 본 문서는 최종 프로젝트에서 사용할 AWS 클라우드 시스템에 대한 사용 계획서로, 제한된 자원(시간, 비용)을 효율적으로 사용하고 시연·발표까지 배포 환경을 안정적으로 운영하기 위한 클라우드 시스템 구축의 기본 설계 문서로 활용하기 위함

## 시스템명

> VLM 기반 영상 관제 솔루션 (웹 관제 대시보드 + AI 영상 분석 서버)

## 사용기간

> 2026년 12월 10일 ~ 2027년 02월 02일 (중간 배포 테스트 12/10~12/18 포함, 리소스 유지 55일, 실제 가동 32일)

## 배경 및 목적

1.  주·야간(IR) 공개 데이터셋 영상(가상 카메라 cam1·cam2)과 교육장 실제 카메라(cam3·cam4) 영상에서 사람을 탐지하고 ROI 규칙으로 침입·배회·이탈·쓰러짐을 판정해 이벤트 생성 즉시 관제 요원에게 알리고, VLM이 유형별로 비동기 판정(즉시 판정은 모든 이벤트, 구간 판정은 배회·쓰러짐)해 출동을 권고하면 관제 요원이 이벤트를 골라 출동을 결정하고 출동 요원 모바일 앱으로 알리는 영상 관제 시스템을 클라우드에 배포하여 외부에서 접속 가능한 형태로 시연

2.  GPU가 필요한 작업(모델 학습, AI 엔진 추론, VLM 판정)과 영상 수집·녹화는 제공된 팀 GPU 서버(VLM은 RTX 5080 16GB, 엔진은 RTX 4060 Ti 16GB)에서 수행하고, AWS에는 app-server 1대와 DB(RDS)를 통합 배포·시연·성능 측정용으로 두어 비용을 최소화. AWS GPU 서버(g6.xlarge)는 팀 GPU 서버로 감당하지 못하는 작업(야간 학습, VLM 일괄 평가)과 발표 리허설·당일 예비용으로만 짧게 사용 (근거는 2.4)

3.  수행계획서 6단계(통합 테스트, 성능 비교 및 배포)와 5회차 멘토링(01.23) 목표인 AWS 배포를 수행하고, 발표회(02.02)에서 클라우드 환경으로 시연

4.  로컬(단일 PC)과 클라우드(AWS app-server + 팀 GPU 서버) 환경의 지연 시간을 비교하여 성능 테스트 결과서의 근거로 활용

<!-- -->

2.  **클라우드 구성**

## 기본 사항

<table>
<colgroup>
<col style="width: 9%" />
<col style="width: 22%" />
<col style="width: 14%" />
<col style="width: 29%" />
<col style="width: 23%" />
</colgroup>
<thead>
<tr class="header">
<th><strong>Region</strong></th>
<th><strong>Service</strong></th>
<th><strong>VPC(VNets)</strong></th>
<th><strong>일일 사용 시간</strong></th>
<th><strong>총 사용 일수</strong></th>
</tr>
<tr class="odd">
<th>서울</th>
<th><blockquote>
<p>10</p>
<p>(EC2, EBS, VPC, RDS, S3, CloudWatch, SNS, Budgets, EventBridge, Data Lifecycle Manager)</p>
</blockquote></th>
<th><blockquote>
<p>1</p>
</blockquote></th>
<th><blockquote>
<p>app-server·RDS 9시간</p>
<p>(09:00~18:00, 중간 테스트는 6시간, GPU는 팀 GPU 서버, AWS GPU는 필요 시 총 58시간 이내)</p>
</blockquote></th>
<th><blockquote>
<p>32일 (중간 테스트 7일 포함, 리소스 유지 55일)</p>
</blockquote></th>
</tr>
</thead>
<tbody>
</tbody>
</table>

## AWS Architecture

<img src="media/image5.png" style="width:6.30208in;height:7.94691in" />

> 공개 데이터셋 영상(가상 카메라 cam1·cam2)과 오탐 확인용 교육장 실제 카메라(cam3·cam4) 영상은 팀 GPU 서버의 수집용 MediaMTX가 받아 녹화하고 같은 서버의 AI 엔진에 공급함(영상이 클라우드와 실습실을 오가지 않음, 12/05 멘토 피드백). 웹 시청은 app-server의 송출용 MediaMTX가 보는 사람이 있을 때만 WireGuard VPN 터널로 영상을 받아 WebRTC로 내보냄. AI 엔진은 탐지·판정 결과를 MQTT(8883, TLS)로 VPN 터널을 거쳐 app-server에 보냄(실습실 → AWS로 여는 포트는 WireGuard 51820/udp 하나). 백엔드는 이벤트를 저장해 생성 즉시 웹에 알리고, 팀 GPU 서버의 VLM을 HTTP(8000, VPN 터널)로 호출해 받은 즉시 판정(모든 이벤트)·구간 판정(배회·쓰러짐. 구간 영상은 VLM이 같은 서버의 수집 MediaMTX에서 직접 읽음)을 SSE로 이벤트에 추가함. 관제 요원이 이벤트를 골라 출동을 확정하면 출동 요원 모바일 앱에 푸시로 알림. DB는 프라이빗 서브넷의 RDS(단일 AZ)에 두고, 이벤트 클립과 근거 프레임(snapshot)은 S3에 7일(cam3·cam4 근거 프레임은 30일) 보관함. 학습도 팀 GPU 서버에서 수행하고 가중치만 S3에 백업함. AWS GPU 서버(g6.xlarge)는 평소 꺼 두고, 넘치는 작업과 시연 예비용으로 필요할 때만 같은 서브넷에서 켬(2.4). 이미지는 GitHub Actions가 빌드해 Docker Hub에 올리고, 각 서버가 docker compose pull로 받아 배포함.

## 구성 내용

<table>
<colgroup>
<col style="width: 15%" />
<col style="width: 21%" />
<col style="width: 25%" />
<col style="width: 36%" />
</colgroup>
<thead>
<tr class="header">
<th><strong>서비스명</strong></th>
<th><strong>사양</strong></th>
<th><strong>규격</strong></th>
<th><strong>용도</strong></th>
</tr>
<tr class="odd">
<th><p>app-server</p>
<p>(EC2 t3.large)</p></th>
<th><ul>
<li><p>vCPU : 2</p></li>
<li><p>RAM : 8GiB</p></li>
<li><p>SSD : 30GB (gp3, 암호화)</p></li>
</ul></th>
<th><ul>
<li><blockquote>
<p>OS: Ubuntu 24.04 LTS</p>
</blockquote></li>
<li><blockquote>
<p>Docker Compose</p>
</blockquote></li>
<li><blockquote>
<p>MediaMTX(WebRTC 송출 전용), Mosquitto</p>
</blockquote></li>
<li><blockquote>
<p>WireGuard(VPN 서버)</p>
</blockquote></li>
<li><blockquote>
<p>Backend, Nginx (DB는 RDS)</p>
</blockquote></li>
</ul></th>
<th><ul>
<li><p>웹 실시간 영상 송출(팀 GPU 서버에서 VPN 터널로 받음)</p></li>
<li><p>MQTT 브로커</p></li>
<li><p>백엔드 API·SSE, 웹 대시보드</p></li>
</ul></th>
</tr>
<tr class="header">
<th><p>팀 GPU 서버</p>
<p>(AWS 외부, 제공 장비)</p></th>
<th><ul>
<li><p>GPU : RTX 5080 16GB(VLM) + RTX 4060 Ti 16GB(엔진, 12/14 추가)</p></li>
<li><p>CPU : Core Ultra 9 285K</p></li>
<li><p>SSD : 2TB</p></li>
</ul></th>
<th><ul>
<li><blockquote>
<p>Docker + NVIDIA Container Toolkit</p>
</blockquote></li>
<li><blockquote>
<p>MediaMTX(영상 수집·녹화), GStreamer 1.24, YOLO, VLM</p>
</blockquote></li>
<li><blockquote>
<p>WireGuard(VPN 클라이언트, WireGuard 앱), snapshot-uploader(근거 프레임 S3 업로드)</p>
</blockquote></li>
<li><blockquote>
<p>AWS 비용 없음</p>
</blockquote></li>
<li><blockquote>
<p>매일 18시 전원 차단(실습실 정책)</p>
</blockquote></li>
</ul></th>
<th><ul>
<li><p>영상 수집·녹화(가상 카메라 cam1·cam2 송출, 실제 카메라 cam3·cam4는 실습실 LAN으로 수신)와 AI 엔진(사람 탐지·추적, ROI 판정. 엔진 컨테이너 1개가 cam1\~cam4 처리)</p></li>
<li><p>VLM 즉시·구간 판정과 출동 시 인상착의(사람 여부, 배회 행동·쓰러짐 확인, 출동 권고)</p></li>
<li><p>모델 학습·평가</p></li>
</ul></th>
</tr>
<tr class="odd">
<th><p>gpu-server</p>
<p>(EC2 g6.xlarge, 필요 시만)</p></th>
<th><ul>
<li><blockquote>
<p>vCPU : 4</p>
</blockquote></li>
<li><blockquote>
<p>RAM : 16GiB</p>
</blockquote></li>
<li><blockquote>
<p>GPU : NVIDIA L4 24GB</p>
</blockquote></li>
<li><blockquote>
<p>SSD : 100GB (gp3, 암호화)</p>
</blockquote></li>
</ul></th>
<th><ul>
<li><p>OS: Ubuntu 24.04 (Deep Learning AMI)</p></li>
<li><p>팀 GPU 서버와 같은 Docker Compose</p></li>
<li><p>평소 중지, 총 58시간 이내</p></li>
</ul></th>
<th><ul>
<li><p>넘치는 작업(야간 학습, VLM 일괄 평가)</p></li>
<li><p>발표 리허설·당일 예비(팀 GPU 서버 대체)</p></li>
</ul></th>
</tr>
<tr class="header">
<th><p>RDS</p>
<p>(db.t4g.micro, 단일 AZ)</p></th>
<th><ul>
<li><blockquote>
<p>vCPU : 2</p>
</blockquote></li>
<li><blockquote>
<p>RAM : 1GiB</p>
</blockquote></li>
<li><blockquote>
<p>SSD : 20GB (gp3, 암호화)</p>
</blockquote></li>
</ul></th>
<th><ul>
<li><p>PostgreSQL(12/07 확정)</p></li>
<li><p>프라이빗 서브넷 a(DB)·c(서브넷 그룹용)</p></li>
<li><p>퍼블릭 접근 끔, SSL 강제</p></li>
<li><p>자동 백업 7일·특정 시점 복구</p></li>
</ul></th>
<th><ul>
<li><p>DB(카메라·이벤트·VLM 판정·관제 라벨·요원·출동)</p></li>
<li><p>장애 시 자동 백업에서 특정 시점 복구(이중화는 운영 시 적용 방안)</p></li>
</ul></th>
</tr>
<tr class="odd">
<th>Storage</th>
<th><ul>
<li><p>S3 Standard</p></li>
</ul></th>
<th><ul>
<li><blockquote>
<p>20GB</p>
</blockquote></li>
<li><blockquote>
<p>퍼블릭 액세스 차단, 기본 암호화·버전 관리</p>
</blockquote></li>
<li><blockquote>
<p>AWS 서버는 IAM 역할, 팀 GPU 서버는 용도별 IAM 사용자 키로 접근(근거 프레임 업로드 키는 snapshots/*에 PutObject만)</p>
</blockquote></li>
</ul></th>
<th><ul>
<li><p>이벤트 클립(clips/)·근거 프레임(snapshots/), 7일 후 자동 삭제(cam3·cam4 근거 프레임은 라벨 입력·오탐 분석용으로 30일)</p></li>
<li><p>모델 가중치 백업</p></li>
</ul></th>
</tr>
<tr class="header">
<th>Network</th>
<th><ul>
<li><p>VPC 1개 (10.0.0.0/16)</p></li>
<li><p>퍼블릭 서브넷 1개 (10.0.1.0/24), 프라이빗 서브넷 2개 (10.0.2.0/24·10.0.3.0/24, RDS)</p></li>
<li><p>Elastic IP 1개</p></li>
</ul></th>
<th><ul>
<li><blockquote>
<p>Security Group: 80/443(106.240.75.208/28, 로그인 적용 후 전체), 8189/udp. 22는 열지 않고 SSM Session Manager로 접속</p>
</blockquote></li>
<li><blockquote>
<p>51820/udp(WireGuard)는 0.0.0.0/0(실습실 공인 IP가 바뀌어도 수정 불필요, 등록된 키가 아니면 응답하지 않음), MQTT 8883·VLM 8000·Playback 9996·영상 중계 8554는 VPN 터널 안에서만 사용(8883은 예비 gpu-server용으로 gpu-sg만 허용), db-sg 5432는 app-sg에서만, 프라이빗 서브넷은 NACL로 한 번 더 제한</p>
</blockquote></li>
</ul></th>
<th><ul>
<li><p>팀 GPU 서버 연결</p></li>
<li><p>고정 시연 주소</p></li>
</ul></th>
</tr>
<tr class="odd">
<th>모니터링</th>
<th><ul>
<li><p>CloudWatch 알람·SNS</p></li>
<li><p>AWS Budgets</p></li>
<li><p>EventBridge</p></li>
</ul></th>
<th><ul>
<li><blockquote>
<p>예산 알림 50%·80%·100%, EC2 상태 검사 실패 시 자동 복구, 디스크·RDS 여유 공간 알림</p>
</blockquote></li>
<li><blockquote>
<p>매일 18:00 자동 중지(EventBridge, EC2·RDS)</p>
</blockquote></li>
</ul></th>
<th><ul>
<li><p>비용 초과 방지, 서버 이상 알림·자동 복구</p></li>
</ul></th>
</tr>
</thead>
<tbody>
</tbody>
</table>

## 

## 선정 근거

> 피드백에 따라 AWS GPU 서버를 다시 검토해 상시 가동은 빼고 필요할 때만 쓰는 보조로 두었으며, 남은 서비스마다 선택한 이유와 검토한 대안을 정리함. 요금은 서울 리전 Linux 온디맨드 단가.

<table>
<colgroup>
<col style="width: 11%" />
<col style="width: 19%" />
<col style="width: 33%" />
<col style="width: 34%" />
</colgroup>
<thead>
<tr class="header">
<th><strong>항목</strong></th>
<th><strong>선택</strong></th>
<th><strong>근거</strong></th>
<th><strong>검토한 대안</strong></th>
</tr>
<tr class="odd">
<th>GPU 서버</th>
<th><p>제공된 팀 GPU 서버</p>
<p>+ AWS g6.xlarge 단기 보조(넘치는 작업·시연 예비)</p></th>
<th><ul>
<li><blockquote>
<p>VLM 기준안 Qwen3-VL 4B는 원본 정밀도 가중치 약 8.9GB로 RTX 5080 16GB에 들어감(VLM 설계·실험 계획 5.1)</p>
</blockquote></li>
<li><blockquote>
<p>AI 엔진(YOLO)은 12/14에 추가한 RTX 4060 Ti 16GB에서 따로 실행(두 카메라 15fps, 엔진 VRAM 508MiB)</p>
</blockquote></li>
<li><blockquote>
<p>GPU가 1대뿐이고 18시에 전원이 꺼져, 학습과 VLM 실험이 겹치면 일정이 밀릴 수 있음. 이때 넘치는 작업만 AWS g6.xlarge에서 처리(약 40시간)</p>
</blockquote></li>
<li><blockquote>
<p>발표 리허설·당일에는 실습실 네트워크·전원 문제에 대비해 AWS g6.xlarge를 예비로 대기(약 18시간)</p>
</blockquote></li>
<li><blockquote>
<p>상시 가동(v1.0) 대신 필요할 때만 켜서 총비용 약 42.3만 → 25.9만원(같은 환율 기준)</p>
</blockquote></li>
</ul></th>
<th><ul>
<li><p>g6.xlarge 상시 가동(L4 24GB, $0.9896/h, v1.0안): 4B는 팀 서버에 들어가 상시 가동은 불필요. 1/9 모델 확정에서 8B급이 필요하면(VLM Plan B-3) 2~3단계에만 추가(2.5)</p></li>
<li><p>g4dn.xlarge(T4 16GB): 팀 서버와 같은 16GB라 이점 없음</p></li>
<li><p>팀 GPU 서버만 사용: 추가 비용은 없지만 GPU 1대를 학습·VLM 실험이 나눠 쓰고 18시에 꺼져 일정 위험이 남음. 주간에 체크포인트로 이어 하고, 모자란 만큼만 AWS로 넘김</p></li>
</ul></th>
</tr>
<tr class="header">
<th>서비스 서버</th>
<th><p>EC2 t3.large</p>
<p>(2 vCPU, 8GiB, $0.104/h)</p></th>
<th><ul>
<li><blockquote>
<p>Nginx·MediaMTX(송출)·Mosquitto·백엔드 컨테이너 4개와 WireGuard를 한 대에서 실행(DB는 RDS, 영상 수집·녹화는 팀 GPU 서버)</p>
</blockquote></li>
<li><blockquote>
<p>8GiB로 백엔드·브로커와 영상 송출에 여유</p>
</blockquote></li>
<li><blockquote>
<p>영상은 재인코딩 없이 중계만 하므로(송출 파일은 미리 인코딩) 버스트형 CPU로 충분</p>
</blockquote></li>
</ul></th>
<th><ul>
<li><p>t3.medium(4GiB, $0.052/h): DB가 빠져 가능할 수 있으나 백엔드(FastAPI) 메모리 사용량을 아직 재지 않아 여유를 둠. 1차 배포에서 메모리 사용량을 재고 줄일지 결정(절감액 약 2.0만원)</p></li>
<li><p>t3.xlarge(16GiB, $0.208/h): 약 4.0만원 추가, 필요 이상</p></li>
<li><p>m5.large(8GiB, $0.118/h): 같은 메모리에 더 비쌈</p></li>
</ul></th>
</tr>
<tr class="odd">
<th>리전</th>
<th><p>서울</p>
<p>(ap-northeast-2)</p></th>
<th><ul>
<li><blockquote>
<p>팀·시연 장소와 팀 GPU 서버가 국내라 지연이 가장 짧음</p>
</blockquote></li>
</ul></th>
<th><ul>
<li><p>-</p></li>
</ul></th>
</tr>
<tr class="header">
<th>네트워크</th>
<th><p>VPC 1개, 퍼블릭 서브넷 1개, 프라이빗 서브넷 2개</p>
<p>Elastic IP 1개</p></th>
<th><ul>
<li><blockquote>
<p>app-server(필요 시 gpu-server)는 퍼블릭 서브넷에 두고, RDS는 가용 영역 2개의 서브넷이 필요해 프라이빗 서브넷 2개에 둠. 프라이빗 서브넷은 밖으로 나갈 일이 없어 NAT 게이트웨이는 두지 않음</p>
</blockquote></li>
<li><blockquote>
<p>Elastic IP는 고정 시연 주소, Let's Encrypt IP 인증서, WebRTC 공인 주소에 필요</p>
</blockquote></li>
</ul></th>
<th><ul>
<li><p>ALB·Route 53·ACM: 인스턴스 1대라 부하 분산이 필요 없고 도메인을 쓰지 않음</p></li>
</ul></th>
</tr>
<tr class="odd">
<th>스토리지</th>
<th><p>EBS gp3 30GB + 100GB</p>
<p>S3 Standard 20GB</p></th>
<th><ul>
<li><blockquote>
<p>EBS 30GB(app-server): OS·이미지·로그(DB는 RDS, 녹화는 팀 GPU 서버). 매일 스냅샷 7개 보관(Data Lifecycle Manager)</p>
</blockquote></li>
<li><blockquote>
<p>EBS 100GB(gpu-server): 학습 데이터·모델 가중치·Docker 이미지. 예비 전환을 위해 2/2까지 유지</p>
</blockquote></li>
<li><blockquote>
<p>S3: 서버를 꺼도 남는 백업. 이벤트 클립·근거 프레임(7일, cam3·cam4 근거 프레임은 30일)을 남겨 팀 GPU 서버가 꺼져도 이벤트 영상과 근거 프레임을 볼 수 있음</p>
</blockquote></li>
</ul></th>
<th><ul>
<li><p>S3 Standard-IA: 최소 보관 기간 과금이 있어 짧은 프로젝트에 불리</p></li>
</ul></th>
</tr>
<tr class="header">
<th>DB</th>
<th><p>RDS db.t4g.micro</p>
<p>(단일 AZ, PostgreSQL)</p></th>
<th><ul>
<li><blockquote>
<p>단일 AZ(12/08 강사 의견·멘토 동의로 DB 이중화 제외): 시연에서 장애 전환을 보여 줄 계획이 없어 대기 DB를 두지 않음. Multi-AZ는 운영 시 적용 방안으로만 기록</p>
</blockquote></li>
<li><blockquote>
<p>자동 백업 7일·특정 시점 복구로 app-server가 손상돼도 데이터가 남음</p>
</blockquote></li>
<li><blockquote>
<p>프라이빗 서브넷에 두고 app-server에서만 접근(db-sg, NACL)</p>
</blockquote></li>
<li><blockquote>
<p>최소 사양이라 약 1.7만원(인스턴스 1.0만 + 스토리지 0.7만), app-server와 같이 18:00 자동 중지</p>
</blockquote></li>
</ul></th>
<th><ul>
<li><blockquote>
<p>app-server DB 컨테이너(1.4안): 추가 비용은 없지만 백업·이중화가 없어 서버가 손상되면 데이터 유실</p>
</blockquote></li>
<li><blockquote>
<p>RDS Multi-AZ: 약 1.7만원 더 들고, 시연에서 장애 전환을 보여 줄 계획이 없어 제외(12/08). 운영 시 적용 방안</p>
</blockquote></li>
<li><blockquote>
<p>Aurora: 최소 구성도 RDS보다 비싸고 이 규모에는 기능이 과함</p>
</blockquote></li>
</ul></th>
</tr>
<tr class="odd">
<th>보안</th>
<th><p>보안 그룹 3개 + NACL</p>
<p>서비스 인증, Nginx 요청 제한</p></th>
<th><ul>
<li><blockquote>
<p>방화벽 보강(12/05 멘토 피드백): 서브넷(NACL) → 서버(보안 그룹) → 호스트(내부 포트 비공개) → 서비스 인증 순으로 막음</p>
</blockquote></li>
<li><blockquote>
<p>실습실 → AWS는 WireGuard(51820/udp)만 열고, MQTT(8883, 자체 CA TLS)·VLM 호출·Playback·영상 중계는 모두 VPN 터널 안에서 사용</p>
</blockquote></li>
<li><blockquote>
<p>보안 그룹은 IP·포트만 보므로 열린 포트는 웹 로그인, MediaMTX 계정·WHEP 인증, MQTT 장비별 계정·토픽 ACL로 한 번 더 막음(추가 비용 없음)</p>
</blockquote></li>
</ul></th>
<th><ul>
<li><blockquote>
<p>AWS WAF: ALB가 필요해 비용이 커짐</p>
</blockquote></li>
<li><blockquote>
<p>AWS Network Firewall: 엔드포인트 시간당 비용이 커서 제외</p>
</blockquote></li>
</ul></th>
</tr>
<tr class="header">
<th>운영</th>
<th><p>EventBridge</p>
<p>CloudWatch 알람·SNS, Budgets</p>
<p>GitHub Actions·Docker Hub</p></th>
<th><ul>
<li><blockquote>
<p>매일 18:00 자동 중지(EC2·RDS, 팀 GPU 서버 전원 차단 시각과 맞춤. 중지한 RDS는 7일 뒤 자동으로 켜지므로 휴일에도 규칙 실행)와 예산 알림으로 비용 초과 방지. CloudWatch 알람(EC2 상태 검사 실패 시 자동 복구, 디스크·RDS 여유 공간)은 SNS 이메일로 받음. 기본 기능은 추가 비용 없음</p>
</blockquote></li>
<li><blockquote>
<p>gpu-server는 작업이 끝나면 스스로 중지(야간 학습은 18:00 자동 중지 대상에서 제외)</p>
</blockquote></li>
<li><blockquote>
<p>배포는 GitHub Actions가 이미지를 빌드해 Docker Hub에 올리고 각 서버가 docker compose pull로 받음(AWS 비용 없음)</p>
</blockquote></li>
</ul></th>
<th><ul>
<li><p>-</p></li>
</ul></th>
</tr>
</thead>
<tbody>
</tbody>
</table>

- 팀 GPU 서버 사용 전제: 실습실 네트워크에서 AWS로 51820/udp(WireGuard) 아웃바운드가, 실습실에서 시연 화면을 볼 때는 8189/udp(WebRTC)도 열려 있어야 함. 12/09 실습실 PC 기준으로 51820/udp·443/udp·22/tcp(SSH) 통과를 확인했고(8189/udp와 팀 GPU 서버 실연결은 1차 테스트에서 확인), 나중에 51820이 막히면 터널을 살리는 대안을 443/udp로 옮기기 → TCP 443으로 감싸기(wstunnel) → Tailscale 순서로 씀. MQTT도 터널 안이라 8883은 따로 열지 않음(인프라 구성도 6장 \#9)

- 엔진 → MQTT(8883), 백엔드 → VLM(8000) 호출, 백엔드 → Playback(9996), 웹 송출용 영상 중계(8554)는 팀 GPU 서버가 먼저 접속하는 WireGuard VPN 터널로 구성해 팀 GPU 서버의 인바운드 포트를 열지 않음

- 팀 GPU 서버는 실습실 정책으로 매일 18시에 전원이 꺼짐. app-server와 RDS도 같은 18:00에 자동 중지해 운영 시간을 09:00~18:00(일 9시간)으로 맞추고, 통합 테스트는 이 시간 안에서 함. 학습은 에폭마다 체크포인트를 저장해 다음 날 이어 하고, 일정이 모자라면 야간 학습만 AWS gpu-server에서 수행

- 엔진은 RTX 4060 Ti, VLM은 RTX 5080으로 나눴지만(12/14) 학습은 이 GPU를 함께 쓰므로 통합 테스트·시연 시간에는 학습을 멈춤(GPU PC 사용계획서). 아침 전원 켜는 담당을 정하고, 발표 당일 팀 GPU 서버 가동과 네트워크를 미리 확인

- AWS gpu-server를 쓰려면 GPU 인스턴스 사용 한도(Service Quotas, G 계열 4 vCPU) 증설을 12/28 전에 신청하고, 1단계에 같은 Docker Compose로 한 번 띄워 예비 전환을 확인

- 중간 배포 테스트(1차 12/10·12/11·12/14, 2차 12/15~12/18, 수업일 7일): 로컬에서는 한 환경이라 문제없던 컨테이너 간 통신이 서버를 나누면 달라질 수 있어, 배포 직전이 아니라 학습·개발 중에 app-server를 미리 올려 확인함. 1차는 실습실 아웃바운드·WireGuard 연결, 엔진 컨테이너 → 터널 안 MQTT 접속(자체 CA 인증서 검증), 터널을 거친 영상 중계(수집 MediaMTX → 송출 MediaMTX), 송출 MediaMTX → 실습실 브라우저 WebRTC 재생(8189/udp, 공인 IP 설정), 2차는 엔진 → MQTT 8883(터널 안, TLS) → 백엔드 → RDS 저장 → 웹 SSE 기본 흐름(12/19 3회차 멘토링 전). 안 되면 12/28 전에 대안(WebRTC TCP·TURN, VPN 포트·구성)을 정함. 테스트 중에는 Elastic IP 대신 자동 공인 IP를 씀. 1차는 12/14, 2차는 12/16에 완료함(2차: 침입·배회·쓰러짐 카드, 실시간 영상·박스, 이벤트 상세 표시 확인. 팀원별 공인 IP가 달라 app-sg 80·443 출발지를 106.240.75.208/28로 넓힘)

## 예상 비용 

<table>
<colgroup>
<col style="width: 10%" />
<col style="width: 28%" />
<col style="width: 6%" />
<col style="width: 9%" />
<col style="width: 9%" />
<col style="width: 13%" />
<col style="width: 23%" />
</colgroup>
<thead>
<tr class="header">
<th><strong>Region</strong></th>
<th><strong>Service 명 (유형)</strong></th>
<th><strong>수량</strong></th>
<th><strong>일사용</strong></th>
<th><strong>총사용</strong></th>
<th><strong>예상비용</strong></th>
<th><strong>비고</strong></th>
</tr>
<tr class="odd">
<th>서울</th>
<th><blockquote>
<p>Amazon EC2</p>
<p>(t3.large)</p>
</blockquote></th>
<th><blockquote>
<p>1</p>
</blockquote></th>
<th>9H</th>
<th>267H</th>
<th><blockquote>
<p>40,466원</p>
</blockquote></th>
<th><blockquote>
<p>OS: Linux(Ubuntu), 중간 테스트 42H 포함</p>
<p>vCPU: 2 MEM: 8GiB</p>
<p>$0.104/h</p>
</blockquote></th>
</tr>
<tr class="header">
<th>서울</th>
<th><blockquote>
<p>Amazon EC2</p>
<p>(g6.xlarge)</p>
</blockquote></th>
<th><blockquote>
<p>1</p>
</blockquote></th>
<th>필요 시</th>
<th>58H</th>
<th><blockquote>
<p>83,643원</p>
</blockquote></th>
<th><blockquote>
<p>GPU: NVIDIA L4 24GB</p>
<p>넘치는 작업 40H + 시연 예비 18H</p>
<p>$0.9896/h</p>
</blockquote></th>
</tr>
<tr class="odd">
<th>서울</th>
<th><blockquote>
<p>Data Transfer Out</p>
<p>(인터넷 송신)</p>
</blockquote></th>
<th><blockquote>
<p>1</p>
</blockquote></th>
<th>-</th>
<th>220GB</th>
<th><blockquote>
<p>40,396원</p>
</blockquote></th>
<th><blockquote>
<p>WebRTC 시청·웹 접속 150GB</p>
<p>이벤트 클립·근거 프레임 보기, VLM 호출 등 약 5GB</p>
<p>중간 테스트 약 60GB</p>
<p>합계 약 215GB를 220GB로 올려 잡음</p>
<p>$0.126/GB</p>
</blockquote></th>
</tr>
<tr class="header">
<th>서울</th>
<th><blockquote>
<p>Amazon EBS</p>
<p>(gp3)</p>
</blockquote></th>
<th><blockquote>
<p>2</p>
</blockquote></th>
<th>24H</th>
<th>55일·37일</th>
<th><blockquote>
<p>23,701원</p>
</blockquote></th>
<th><blockquote>
<p>30GB(12/10부터 55일) + 100GB(gpu-server, 37일)</p>
<p>$0.0912/GB-월</p>
<p>(중지 중에도 과금)</p>
</blockquote></th>
</tr>
<tr class="odd">
<th>서울</th>
<th><blockquote>
<p>Amazon RDS</p>
<p>(db.t4g.micro, 단일 AZ)</p>
</blockquote></th>
<th><blockquote>
<p>1</p>
</blockquote></th>
<th>9H</th>
<th>267H</th>
<th><blockquote>
<p>9,727원</p>
</blockquote></th>
<th><blockquote>
<p>PostgreSQL, vCPU: 2 MEM: 1GiB</p>
<p>18:00 자동 중지</p>
<p>$0.025/h</p>
</blockquote></th>
</tr>
<tr class="header">
<th>서울</th>
<th><blockquote>
<p>Amazon RDS</p>
<p>스토리지 (gp3)</p>
</blockquote></th>
<th><blockquote>
<p>1</p>
</blockquote></th>
<th>24H</th>
<th>55일</th>
<th><blockquote>
<p>7,000원</p>
</blockquote></th>
<th><blockquote>
<p>20GB</p>
<p>자동 백업 7일은 DB 크기 이내 무료</p>
<p>$0.131/GB-월(중지 중에도 과금)</p>
</blockquote></th>
</tr>
<tr class="odd">
<th>서울</th>
<th><blockquote>
<p>Amazon EBS</p>
<p>스냅샷</p>
</blockquote></th>
<th><blockquote>
<p>1</p>
</blockquote></th>
<th>24H</th>
<th>55일</th>
<th><blockquote>
<p>1,336원</p>
</blockquote></th>
<th><blockquote>
<p>app-server 볼륨 매일, 7개 보관</p>
<p>증분 저장 약 10GB 가정</p>
<p>$0.05/GB-월</p>
</blockquote></th>
</tr>
<tr class="header">
<th>서울</th>
<th><blockquote>
<p>Public IPv4</p>
<p>(Elastic IP 등)</p>
</blockquote></th>
<th><blockquote>
<p>2</p>
</blockquote></th>
<th>24H</th>
<th>988H</th>
<th>7,199원</th>
<th><blockquote>
<p>Elastic IP 888H + GPU 자동 IP 58H + 테스트 자동 IP 42H</p>
<p>$0.005/h</p>
</blockquote></th>
</tr>
<tr class="odd">
<th>서울</th>
<th><blockquote>
<p>Amazon Simple Storage</p>
<p>Service (S3)</p>
</blockquote></th>
<th><blockquote>
<p>1</p>
</blockquote></th>
<th>24H</th>
<th><blockquote>
<p>37일</p>
</blockquote></th>
<th><blockquote>
<p>2,356원</p>
</blockquote></th>
<th><blockquote>
<p>20GB 기준</p>
<p>요청 비용 포함</p>
</blockquote></th>
</tr>
<tr class="header">
<th>서울</th>
<th><blockquote>
<p>Amazon CloudWatch</p>
<p>/ AWS Budgets</p>
<p>/ EventBridge / SNS</p>
</blockquote></th>
<th><blockquote>
<p>1</p>
</blockquote></th>
<th>-</th>
<th>-</th>
<th><blockquote>
<p>0원</p>
</blockquote></th>
<th><blockquote>
<p>무료 범위(알람 10개·SNS 이메일 1,000건 이내)</p>
</blockquote></th>
</tr>
<tr class="odd">
<th></th>
<th><blockquote>
<p><strong>소계</strong></p>
</blockquote></th>
<th></th>
<th></th>
<th></th>
<th><blockquote>
<p><strong>215,824원</strong></p>
</blockquote></th>
<th><blockquote>
<p>USD 148.10 + VAT</p>
</blockquote></th>
</tr>
<tr class="header">
<th></th>
<th><blockquote>
<p><strong>예비비 (20%)</strong></p>
</blockquote></th>
<th></th>
<th></th>
<th></th>
<th><blockquote>
<p><strong>43,165원</strong></p>
</blockquote></th>
<th><blockquote>
<p>중지 누락·환율 변동 대비</p>
</blockquote></th>
</tr>
<tr class="odd">
<th></th>
<th><blockquote>
<p><strong>총 예상 비용</strong></p>
</blockquote></th>
<th></th>
<th></th>
<th></th>
<th><blockquote>
<p><strong>258,989원</strong></p>
</blockquote></th>
<th></th>
</tr>
</thead>
<tbody>
</tbody>
</table>

- 상기 비용에는 VAT(10%)가 포함된 금액임

- 사용 기간은 2026.12.10~2027.02.02이며, 가동일은 12/28~2/2의 평일(휴강일 12/31·1/1·1/11·1/25 제외)과 멘토링 토요일(1/9, 1/23)을 합한 25일에 중간 배포 테스트 7일(12/10·12/11·12/14~12/18)을 더한 32일임

- 단계별 EC2 요금: 0단계 중간 배포 테스트 12/10~12/18 (app-server 7일 × 6H = 42H, 6,366원), 1단계 환경 구축·배포 리허설 12/28~1/9 (app-server 9H/일 12,276원 + gpu-server 넘치는 작업 최대 20H 28,842원), 2단계 통합 테스트·AWS 배포 1/12~1/23 (app-server 9H/일 13,640원 + gpu-server 넘치는 작업 최대 20H 28,842원), 3단계 산출물·시연·발표 1/26~2/2 (app-server 9H/일 8,184원 + gpu-server 발표 리허설·당일 예비 18H 25,959원)

- EBS·EBS 스냅샷·RDS 스토리지·Elastic IP·S3는 서버를 중지해도 과금되므로 유지 기간 전체로 계산함. app-server EBS·스냅샷·RDS 스토리지는 12/10부터 55일, Elastic IP·S3·gpu-server EBS는 12/28부터 37일

- 클라우드 서비스 사용에 대한 비용 계산 결과 약 21.6만원(예비비 포함 약 25.9만원)으로 예상됨. 중간 배포 테스트 비용(RDS 포함 약 2.2만원, 21,779원)을 포함하며, AWS GPU 서버를 상시 가동하지 않고 필요할 때만 켜서 v1.0(같은 환율로 다시 계산하면 약 42.3만원)보다 약 16.4만원(39%) 줄어듦. gpu-server를 한 번도 쓰지 않으면 약 13.8만원(138,440원, 예비비 포함). 1.4(약 28.1만원)와 비교하면 RDS·EBS 스냅샷이 약 1.8만원 늘고(RDS는 12/08 단일 AZ로 변경), 영상 수집을 팀 GPU 서버로 옮겨 인터넷 송신이 약 3.7만원 줄어 약 2.2만원 적음

- 산정 비용은 USD이며, 해당 비용을 2026.11.30 서울 외환시장 종가 1,324.8원 기준으로 계산함 (서울 리전 온디맨드 단가). RDS·EBS 스냅샷 단가는 AWS 요금 계산기가 쓰는 AWS 공개 가격표(2026.12.02 게시, 서울 리전)에서 확인함: RDS for PostgreSQL db.t4g.micro 단일 AZ \$0.025/h, 단일 AZ gp3 스토리지 \$0.131/GB-월(12/08 단일 AZ로 변경, Multi-AZ 단가 \$0.051/h·\$0.262/GB-월의 절반), EBS 스냅샷 \$0.05/GB-월

- 데이터 전송은 매달 처음 100GB가 무료(AWS 계정 전체 합산)여서, 적용되면 약 3.5만원 줄어듦(12월 약 60GB, 1월 약 130GB, 2월 약 30GB로 가정). 계정을 다른 팀과 함께 쓰면 무료분이 이미 소진될 수 있어 위 금액에는 반영하지 않음

- t3.large는 CPU를 기준치(30%) 이상으로 오래 쓰면 vCPU-시간당 \$0.05가 추가되며(Unlimited 모드), 평균 60%로 쓰면 약 1.2만원, 가동 시간 내내 100%로 써도 약 2.7만원으로 예비비 안에 들어감

- 예외: VLM 실험(1/9 모델 확정)에서 8B급 모델을 원본 정밀도로 써야 한다고 결정되면 2~3단계(1/12~2/2, 144H)에는 g6.xlarge를 상시 가동함. 계획한 58H 중 2~3단계분 38H를 빼고 106H가 늘어 약 15.4만원(EC2 152,865원 + 공인 IP 772원, EBS는 이미 포함)이 더 들며, 예비비가 아니라 별도 승인으로 처리함

- 비용 관리: 작업 종료 시 즉시 중지 및 매일 18:00 자동 중지(gpu-server는 작업이 끝나면 스스로 중지하고 사용 시간을 기록해 58H 안에서 관리), AWS Budgets 알림, 데일리 스크럼 시 누적 비용 공유, 02.03 전체 리소스 삭제
