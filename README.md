# Railway 시연 배포 폴더

이 폴더는 원본 대시보드 폴더를 건드리지 않고 Railway 배포만 따로 준비하기 위한 작업 공간입니다.

## 구조

```txt
railway/
  backend/  PostGIS 조회 API + 데이터 적재 스크립트
  web/      회사 PC에서 여는 정적 대시보드 웹앱
```

브라우저는 `web` 서비스에 접속하고, `web`은 `backend` API를 호출합니다. 대용량 건물/상가 GeoJSON은 브라우저에 통째로 내려주지 않고 PostGIS에서 필요한 권역만 조회합니다.

## 1. Railway 프로젝트 만들기

1. Railway에서 새 Project를 만듭니다.
2. PostGIS가 가능한 PostgreSQL 서비스를 추가합니다.
3. DB 서비스의 `DATABASE_URL`을 확인합니다.
4. API 서비스는 `railway/backend`를 Root Directory로 배포합니다.
5. Web 서비스는 `railway/web`을 Root Directory로 배포합니다.

## 2. Backend 서비스 변수

`backend` 서비스 Variables:

```txt
DATABASE_URL=${{PostGIS.DATABASE_URL}}
ALLOWED_ORIGINS=https://웹서비스주소.up.railway.app
MAX_FEATURES=8000
```

Railway가 자동 제공하는 `PORT`를 쓰므로 별도 `PORT` 변수는 만들지 않습니다.

배포 후 확인:

```txt
https://API서비스주소.up.railway.app/health
```

## 3. Web 서비스 변수

`web` 서비스 Variables:

```txt
API_BASE_URL=https://API서비스주소.up.railway.app
MAPBOX_TOKEN=pk...
DEMO_PASSWORD=시연용비밀번호
```

`DEMO_PASSWORD`는 선택입니다. 설정하면 메일 링크를 받은 사람이 첫 화면에서 비밀번호를 입력해야 합니다.
`MAPBOX_TOKEN`은 브라우저에서 직접 Mapbox Isochrone API를 호출하는 데 사용됩니다. 토큰 노출이 괜찮다는 전제로 단순한 구조를 유지합니다.

## 4. 데이터 적재

원본 대용량 데이터는 GitHub/Railway repo에 올리지 않고, 내 PC에서 Railway DB로 직접 넣는 방식이 안전합니다.

PowerShell에서:

```powershell
cd "현재원본폴더\railway\backend"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATABASE_URL="Railway PostGIS DATABASE_URL"
python scripts\import_local_data.py
```

스크립트는 원본 폴더의 아래 파일을 읽습니다.

```txt
gangnam_buildings.geojson
gangnam_stores.geojson
gangnam_bus_with_coords.json
```

완료되면 PostGIS 테이블과 공간 인덱스가 만들어집니다.

## 5. 회사에 보낼 링크

메일에는 파일을 첨부하지 말고 Web 서비스 URL만 보냅니다.

```txt
강남 후보지 입지가치 대시보드
https://웹서비스주소.up.railway.app
접속 비밀번호: DEMO_PASSWORD 값
```

## 6. 외부 도메인 허용 확인

회사망에서 아래 도메인이 막히면 일부 기능이 안 뜰 수 있습니다.

```txt
*.up.railway.app
cdn.jsdelivr.net
hangeul.pstatic.net
oapi.map.naver.com
api.mapbox.com
basemaps.cartocdn.com
```

네이버 지도/스트리트뷰 키는 Naver Cloud Console에서 Railway Web 도메인을 허용 도메인에 추가해야 합니다.
