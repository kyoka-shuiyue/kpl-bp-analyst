#!/usr/bin/env python3
"""离线查英雄名字/别名与本地头像；不联网，也不冒充图像分类器。"""
import argparse
import json
from pathlib import Path
import re
from time import perf_counter
import unicodedata

from public_assets import asset_path, cached_image

def normalize(value):
    value=unicodedata.normalize('NFKC',value).strip()
    return re.sub(r'\s+','',value).replace('(','·').replace(')','')

def load_index(skill_dir):
    root=Path(skill_dir).resolve()
    path=root/'assets/recognition/hero-index.json'
    data=json.loads(path.read_text(encoding='utf8'))
    rows=data.get('heroes')
    if not isinstance(rows,list) or not rows:raise ValueError('本地英雄参考索引缺失')
    names=set();ids=set()
    for row in rows:
        name=row.get('name');hero_id=row.get('hero_id')
        if not isinstance(name,str) or not name.strip() or type(hero_id) is not int or hero_id<=0:raise ValueError('英雄名称/ID无效')
        if normalize(name) in names or hero_id in ids:raise ValueError('英雄名称或ID重复')
        names.add(normalize(name));ids.add(hero_id)
        aliases=row.get('aliases',[])
        if not isinstance(aliases,list) or any(not isinstance(a,str) or not a.strip() for a in aliases):raise ValueError('别名须为非空字符串列表')
        rel=row.get('file')
        if not isinstance(rel,str) or not rel:raise ValueError('头像文件路径缺失')
        asset_path(root, rel)
    return data

def lookup(document,query,skill_dir):
    if not isinstance(query,str) or not query.strip():raise ValueError('查询名称不能为空')
    needle=normalize(query);rows=document['heroes']
    matches=[r for r in rows if normalize(r['name'])==needle]
    kind='exact'
    if not matches:
        kind='alias';matches=[r for r in rows if any(normalize(a)==needle for a in r.get('aliases',[]))]
    if not matches:kind='not_found'
    elif len(matches)>1:kind='ambiguous'
    candidates = []
    for row in matches:
        path = asset_path(skill_dir, row['file'])
        candidates.append(dict(name=row['name'], hero_id=row['hero_id'], file=str(path),
                               cached=cached_image(skill_dir, row) is not None))
    return {'query':query,'status':kind,'candidates':candidates}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--names',nargs='+');p.add_argument('--atlas',action='store_true')
    p.add_argument('--skill-dir',type=Path,default=Path(__file__).resolve().parents[1]);a=p.parse_args()
    if not a.names and not a.atlas:p.error('提供--names或--atlas')
    started=perf_counter();data=load_index(a.skill_dir)
    result={'network_used':False,'reference_only_not_image_classification':True,'heroes_in_index':len(data['heroes'])}
    if a.names:result['results']=[lookup(data,name,a.skill_dir) for name in a.names]
    if a.atlas:
        atlas=asset_path(a.skill_dir, 'assets/recognition/hero-atlas.png')
        result['atlas']=str(atlas.resolve());result['atlas_ready']=atlas.is_file()
    result['lookup_ms']=round((perf_counter()-started)*1000,2)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
