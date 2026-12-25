"""Apply isolated MCP changes without copying runtime contacts or data."""
import json,sys
from pathlib import Path
changes=json.loads("[[\"import {readSmart,upsertSmart} from \\\"@/lib/smart-store\\\";\",\"import {readSmart,upsertSmart,saveShadowForecasts} from \\\"@/lib/smart-store\\\";\\nimport {performanceSummary} from \\\"@/lib/smart-performance\\\";\"],[\"notices:rows,history:data.history,backtest:\",\"notices:rows,history:data.history,performance:performanceSummary(analysis.snapshots,analysis.records),backtest:\"],[\"   return respond(body.id??null,{content:[{type:\\\"text\\\",text:JSON.stringify({ok:true,number:notice.number,action:existing?\\\"updated\\\":\\\"created\\\",smsSynced,smartSynced,backtestSaved})}]});\",\"   const shadowSaved=notice.captureShadow===true?await saveShadowForecasts():0;\\n   return respond(body.id??null,{content:[{type:\\\"text\\\",text:JSON.stringify({ok:true,number:notice.number,action:existing?\\\"updated\\\":\\\"created\\\",smsSynced,smartSynced,backtestSaved,shadowSaved})}]});\"]]")
p=Path(sys.argv[1]);s=p.read_text()
for old,new in changes:
    if new in s:continue
    if s.count(old)!=1:raise SystemExit('Unexpected MCP source; review manually')
    s=s.replace(old,new)
p.write_text(s)
