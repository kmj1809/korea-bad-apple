"""북한 행정구역 이름: geoBoundaries(영문 로마자) → 한글.

북한식 표기(두음법칙 없음: 룡천, 녕변, 락원 …)를 따른다.
시·군 이름은 geoBoundaries 2019 판(OCHA ROAP/WFP) 기준이라 그 뒤 개편(예: 경흥군 → 은덕군)은 반영되지 않았다.
"""
from __future__ import annotations

# ADM1 (도·직할시) → 짧은 이름
PROVINCES = {
    "Pyongyang": "평양",
    "Nampo": "남포",
    "South Pyongan": "평남",
    "North Pyongan": "평북",
    "Jagang": "자강",
    "Ryanggang": "량강",
    "South Hamgyong": "함남",
    "North Hamgyong": "함북",
    "South Hwanghae": "황남",
    "North Hwanghae": "황북",
    "Kangwon": "강원",
}

# 같은 로마자가 두 곳인 경우: (이름, 도) 로 구분한다
AMBIGUOUS = {
    ("Unsan", "North Pyongan"): "운산군",
    ("Unsan", "South Pyongan"): "은산군",
}

# geoBoundaries ADM1 에 겹치는 도가 없는 곳 (특구·지구)
FALLBACK_ADM1 = {
    "Kumho": "South Hamgyong",
    "Chongnam": "South Pyongan",
}

# 도 이름을 붙이지 않고 단독으로 쓰는 직할시·특별시 (이름, 도 짧은 이름)
SPECIAL_CITIES = {
    "Pyongyang": ("평양", "평양"),
    "Nampo City": ("남포", "남포"),
    "Rason City": ("라선", "라선"),
}

COUNTIES = {
    "Anak": "안악군", "Anbyon": "안변군", "Anju City": "안주시", "Changdo": "창도군", "Changsong": "창성군",
    "Chollima": "천리마구역", "Cholsan": "철산군", "Cholwon": "철원군", "Chongdan": "청단군",
    "Chongjin City": "청진시", "Chongnam": "청남구", "Chonma": "천마군", "Chonnae": "천내군", "Chosan": "초산군",
    "Haeju City": "해주시", "Hamhung City": "함흥시", "Hamju": "함주군", "Hochon": "허천군", "Hoechang": "회창군",
    "Hoeryong City": "회령시", "Hoeyang": "회양군", "Hongwon": "홍원군", "Huichon City": "희천시",
    "Hwadae": "화대군", "Hwangju": "황주군", "Hwaphyong": "화평군", "Hyangsan": "향산군", "Hyesan City": "혜산시",
    "Ichon": "이천군", "Jaerong": "재령군", "Janggang": "장강군", "Jangjin": "장진군", "Jangphung": "장풍군",
    "Jangyon": "장연군", "Jasong": "자성군", "Jonchon": "전천군", "Jongju City": "정주시", "Jongphyong": "정평군",
    "Junggang": "중강군", "Junghwa": "중화군", "Jungsan": "증산군", "Kabsan": "갑산군", "Kaechon City": "개천시",
    "Kaesong City": "개성시", "Kangdong": "강동군", "Kanggye City": "강계시", "Kangnam": "강남군",
    "Kangryong": "강령군", "Kangso": "강서구역", "Kilju": "길주군", "Kim Chaek City": "김책시",
    "Kim Hyong Gwon": "김형권군", "Kim Hyong Jik": "김형직군", "Kim Jong Suk": "김정숙군", "Kimhwa": "김화군",
    "Koksan": "곡산군", "Kophung": "고풍군", "Kosan": "고산군", "Kosong": "고성군", "Kowon": "고원군",
    "Kujang": "구장군", "Kumchon": "금천군", "Kumgang": "금강군", "Kumho": "금호지구", "Kumya": "금야군",
    "Kusong City": "구성시", "Kwail": "과일군", "Kwaksan": "곽산군", "Kyonghung": "경흥군", "Kyongsong": "경성군",
    "Kyongwon": "경원군", "Maengsan": "맹산군", "Manpho City": "만포시", "Munchon City": "문천시",
    "Mundok": "문덕군", "Musan": "무산군", "Myongchon": "명천군", "Myonggan": "명간군", "Nampo City": "남포시",
    "Nyongbyon": "녕변군", "Nyongwon": "녕원군", "Onchon": "온천군", "Ongjin": "옹진군", "Onsong": "온성군",
    "Orang": "어랑군", "Paechon": "배천군", "Paekam": "백암군", "Pakchon": "박천군", "Phangyo": "판교군",
    "Phihyon": "피현군", "Phungso": "풍서군", "Phyonggang": "평강군", "Phyongsan": "평산군", "Pochon": "보천군",
    "Pongchon": "봉천군", "Pongsan": "봉산군", "Popdong": "법동군", "Pujon": "부전군", "Pukchang": "북창군",
    "Pukchong": "북청군", "Puryong": "부령군", "Pyokdong": "벽동군", "Pyoksong": "벽성군",
    "Pyongsong City": "평성시", "Pyongwon": "평원군", "Pyongyang": "평양시", "Rakwon": "락원군",
    "Rangrim": "랑림군", "Rason City": "라선시", "Rinsan": "린산군", "Riwon": "리원군", "Ryongchon": "룡천군",
    "Ryonggang": "룡강군", "Ryongrim": "룡림군", "Ryongyon": "룡연군", "Sakju": "삭주군", "Samchon": "삼천군",
    "Samjiyon": "삼지연시", "Samsu": "삼수군", "Sangwon": "상원군", "Sariwon City": "사리원시", "Sepho": "세포군",
    "Sijung": "시중군", "Sinchon": "신천군", "Sindo": "신도군", "Sinhung": "신흥군", "Sinkye": "신계군",
    "Sinpho City": "신포시", "Sinphyong": "신평군", "Sinuiju City": "신의주시", "Sinwon": "신원군",
    "Sinyang": "신양군", "Sohung": "서흥군", "Sonchon": "선천군", "Songchon": "성천군", "Songgan": "성간군",
    "Songhwa": "송화군", "Songrim City": "송림시", "Songwon": "송원군", "Suan": "수안군", "Sudong": "수동구",
    "Sukchon": "숙천군", "Sunchon City": "순천시", "Taean": "대안구역", "Taedong": "대동군", "Taegwan": "대관군",
    "Taehongdan": "대홍단군", "Taehung": "대흥군", "Tanchon City": "단천시", "Thaechon": "태천군",
    "Thaethan": "태탄군", "Thongchon": "통천군", "Thosan": "토산군", "Tokchon City": "덕천시",
    "Toksong": "덕성군", "Tongchang": "동창군", "Tongrim": "동림군", "Tongsin": "동신군", "Tukjang": "득장지구",
    "Uiju": "의주군", "Unchon": "은천군", "Unhung": "운흥군", "Unjon": "운전군", "Unjong Dist.": "은정구역",
    "Unpha": "은파군", "Unryul": "은률군", "Usi": "우시군", "Wiwon": "위원군", "Wonsan City": "원산시",
    "Yangdok": "양덕군", "Yodok": "요덕군", "Yomju": "염주군", "Yonan": "연안군", "Yonggwang": "영광군",
    "Yonsa": "연사군", "Yonsan": "연산군", "Yonthan": "연탄군",
}


def label_for(name: str, adm1: str) -> tuple[str, str]:
    """(geoBoundaries 시·군 이름, 소속 도 영문 이름) → ("평북 신의주시", "평북")"""
    if name in SPECIAL_CITIES:
        return SPECIAL_CITIES[name]
    adm1 = adm1 or FALLBACK_ADM1.get(name, "")
    prov = PROVINCES.get(adm1, "")
    ko = AMBIGUOUS.get((name, adm1)) or COUNTIES.get(name, name)
    return (f"{prov} {ko}" if prov else ko), prov
