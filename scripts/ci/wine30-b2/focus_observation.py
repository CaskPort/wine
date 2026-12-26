#!/usr/bin/env python3
"""Exact B2 diagnostic parser, with one focus-only child-summary classifier.

Derived from partial.observation at e2d3bfaad065203ae9c6b8174025abd1f99e4def;
all original raw/XML/abnormal evidence checks are retained. The only additional
classification is a provable user32:input child exit re-count, still incomplete.
The official runtime and partial.py are not modified.
"""
import collections,re
import xml.etree.ElementTree as ET
from decimal import Decimal
import partial

cmp=partial.cmp
req=partial.req

# Pinned stock oracle 9375e13e1e0d25bed4aa7b3eaf318def8bcc74bd:
# include/wine/test.h:696-728 and 791-802; input.c:495,525;
# programs/winetest/main.c:959-1018,1034-1039. Only the two explicit wait
# wrapper source lines are accepted, and only adjacent matching summaries.
SUMMARY=re.compile(r"([0-9a-f]+):input:[0-9.]+ ([0-9]+) tests executed "
                   r"\(([0-9]+) marked as todo, ([0-9]+) as flaky, "
                   r"([0-9]+) failures?\), ([0-9]+) skipped\.")
WAIT=re.compile(r"input\.c:(495|525)(?::[0-9.]+)? ([0-9]+) failures in child process")

def wait_child_accounting(body,pid,status,fail,emitted,summary_count):
    lines=body.splitlines()
    summaries={};marks={}
    for i,line in enumerate(lines):
        summary=SUMMARY.fullmatch(line)
        if summary:
            child=summary.group(1)
            req(child not in summaries,"duplicate child/parent summary PID")
            summaries[child]=(i,int(summary.group(5)))
        if "failures in child process" in line:
            wait=WAIT.fullmatch(line)
            prior=SUMMARY.fullmatch(lines[i-1]) if i else None
            req(wait and prior,"unproven source child wait marker")
            child=prior.group(1);child_fail=int(prior.group(5));count=int(wait.group(2))
            req(child!=pid and child not in marks and 0<count<=255 and count==child_fail,
                "child wait marker does not match unique positive child summary")
            marks[child]=dict(child_pid=child,child_summary_failures=child_fail,
                parent_wait_line=int(wait.group(1)),parent_recount=count)
    req(len(summaries)==summary_count and sum(n for _,n in summaries.values())==fail,
        "unattributed child/parent summary")
    req(pid in summaries and summaries[pid][0]==max(i for i,_ in summaries.values()),
        "missing final parent summary")
    parent_fail=summaries[pid][1]
    req(bool(marks) and set(marks)=={p for p,(_,n) in summaries.items() if p!=pid and n},
        "unmatched nonzero child summary")
    req(fail-emitted==sum(x["parent_recount"] for x in marks.values()) and
        parent_fail==emitted and status==min(parent_fail,255),
        "unexplained child/parent failure count or exit")
    return list(marks.values())

def observation(raw,xml,code):
    rows=cmp.parse(xml)
    root=ET.fromstring(xml.read_text())
    text=raw.read_text()
    starts=list(re.finditer(r"(?m)^([a-z0-9_]+:[a-z0-9_]+) start [^\n]*$",text))
    done=list(re.finditer(r"(?m)^([a-z0-9_]+:[a-z0-9_]+):([0-9a-f]+) done \((-?[0-9]+)\) in ([0-9]+)s ([0-9]+)B$",text))
    req(sorted(m.group(1) for m in starts)==sorted(cmp.EXPECTED) and
        sorted(m.group(1) for m in done)==sorted(cmp.EXPECTED),"missing, extra or duplicate raw suite")
    overflow_seen=[]
    for i,(start,end) in enumerate(zip(starts,done)):
        k=start.group(1);row=rows[k]
        req(end.group(1)==k and start.end()<end.start(),"suite order")
        suite=next(s for s in root if s.attrib["name"]==k)
        body=text[start.end():end.start()]
        tail=text[end.end():starts[i+1].start() if i+1<len(starts) else len(text)]
        pid,status,seconds,size=end.group(2),int(end.group(3)),int(end.group(4)),int(end.group(5))
        req(all(int(x)==0 for x in re.findall(r"Silenced [0-9]+ todos, ([0-9]+) skips and [0-9]+ traces\.",body)),"muted skip")
        counts=re.findall(r" ([0-9]+) tests executed \(([0-9]+) marked as todo, ([0-9]+) as flaky, ([0-9]+) failures?\), ([0-9]+) skipped\.",body)
        total,todo,flaky,fail,skip=[sum(int(x[j]) for x in counts) for j in range(5)]
        req(total==row["tests"] and fail==row["failures"] and skip==row["skipped"] and
            todo+flaky+fail<=total,"raw/XML summary disagreement")
        skips=[];emitted=[];abnormal={}
        for t in suite:
            name=t.attrib["name"]
            if t.find("skipped") is not None:
                skips.append(name);emitted.append(name)
            elif t.find("failure") is not None:
                if re.fullmatch(re.escape(k)+r" (timeout|status -?[0-9]+|output overflow)",name):
                    label=name[len(k)+1:]
                    req(label not in abnormal and cmp.number(t,"assertions")==total and
                        t.get("file")==suite.get("file"),"malformed abnormal testcase")
                    abnormal[label]=t
                else:emitted.append(name)
        # Source report_test_done parses each raw source:line[:time] line
        # into the exact JUnit assertion identity, independently of summary.
        observed=[]
        for line in body.splitlines():
            m=re.fullmatch(r"([^:\n]+):([0-9]+)(?::[0-9.]+)? ((?:Tests skipped: |Test failed: |Test succeeded inside todo block: |Test succeeded inside flaky todo block: ).*)",line)
            if m:observed.append(f"{k} {m[1]}:{m[2]} {m[3]}")
        req(collections.Counter(observed)==collections.Counter(emitted),"raw/XML emitted assertion disagreement")
        # Exact WineHQ winetest report_test_done semantics: timeout=WAIT_TIMEOUT
        # (258), status mismatch compared to emitted failures, output overflow
        # raw marker after done above 32KiB. Source counters can be partial or
        # absent for crash/timeout, so preserve uncounted observed rows as red.
        emitted_fail=len(row["ordinary_failures"])+len(row["unexpected_todo_passes"])
        expected_abnormal={}
        if status==258:
            time=Decimal(suite.attrib["time"])
            req(time>=120 and int(time)==seconds,"invalid timeout timing")
            expected_abnormal["timeout"]=f"Test timeout after {suite.attrib['time']} seconds"
        elif status!=emitted_fail:
            expected_abnormal[f"status {status}"]=f"Test exited with status {status}"
        overflow=list(re.finditer(r"(?m)^"+re.escape(k)+r":"+re.escape(pid)+r" The test prints too much data \(([0-9]+) bytes\)$",tail))
        if overflow:
            req(len(overflow)==1 and int(overflow[0].group(1))==size and size>32768,"malformed output overflow")
            expected_abnormal["output overflow"]=f"Test prints too much data ({size//1024}kB > 32kB)"
            overflow_seen.append(f"{k}:{pid} The test prints too much data ({size} bytes)")
        req(set(abnormal)==set(expected_abnormal),"missing or unexpected abnormal marker")
        for label,t in abnormal.items():
            req(t.findtext("system-out")==expected_abnormal[label],"abnormal XML/raw reason mismatch")
        child_accounting=[]
        if not abnormal:
            req(bool(counts) and total>0 and len(skips)==skip,
                "normal suite missing summary or assertion coverage")
            reasons=[f"skipped assertions: declared={skip}, reported={len(skips)}"] if skip else []
            if emitted_fail!=fail:
                req(k=="user32:input" and suite.get("file")=="dlls/user32/tests/input.c",
                    "normal suite missing summary or assertion coverage")
                child_accounting=wait_child_accounting(body,pid,status,fail,emitted_fail,len(counts))
                reasons.append("failure count disagrees with emitted assertions")
                req(row["incomplete"]==reasons,"unexplained normal incomplete coverage")
                row["incomplete"].append("source-backed child exit re-count in parent summary")
            else:
                req(status==min(fail,255),"normal suite raw exit/XML disagreement")
                req(row["incomplete"]==reasons,"normal non-skip incomplete report")
        else:
            req(bool(row["incomplete"]),"abnormal suite must remain incomplete")
            # Accept only source-backed comparator reasons, all retained.
            reasons=[]
            if not total:reasons.append("zero assertions")
            if skip or skips:reasons.append(f"skipped assertions: declared={skip}, reported={len(skips)}")
            reasons.extend(k+" "+label for label in abnormal)
            if emitted_fail!=fail:reasons.append("failure count disagrees with emitted assertions")
            # For zero-skip reports the aggregate excludes (possibly partial)
            # summarized failures; comparator already checks that arithmetic.
            req(row["incomplete"]==reasons,"unexplained incomplete coverage in abnormal suite")
        row.update(skip_rows=skips,todo=todo,flaky=flaky,
                   raw_status=status,raw_done_seconds=seconds,raw_output_bytes=size,
                   raw_summary_count=len(counts),emitted_failures=emitted_fail,
                   abnormal_events=expected_abnormal)
        if child_accounting:
            row["source_child_exit_accounting"]=child_accounting
    all_overflow=re.findall(r"(?m)^[a-z0-9_]+:[a-z0-9_]+:[0-9a-f]+ The test prints too much data \([0-9]+ bytes\)$",text)
    req(all_overflow==overflow_seen,"unattributed overflow marker")
    req(code==(3 if any(r["failures"] or r["abnormal_events"] for r in rows.values()) else 0),"actual winetest return mismatch")
    return rows

