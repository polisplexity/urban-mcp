"""Reuse the original server; add data, municipal comparison and bounded evidence."""
import json
import re
import signal
import inspect
import functools
import typing
from typing import Annotated,Literal
from pydantic import Field, StrictInt

from pyswmm_mcp import server as upstream
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pyswmm_mcp.errors import PyswmmMcpError
from pyswmm_mcp.output_catalog import OUTPUT_ATTRIBUTES
from . import data,engine,overflow

mcp=MCPServer('urban_mcp_swmm',instructions='Start with swmm_status; harvest a named snapshot and prepare the city. Use baseline/capacity75 municipal runs for the 72-hour comparison, and the explicitly separate five-minute inspection model for interactive/control/hotstart tests. All IDs, paths, units and times must come from returned data. Original simulation_run performs a batch without municipal comparison binding; run_swmm_scenario adds that binding. Read complete comparison CSV pages until next_offset is null. Report network warnings/continuity, hourly regional rain, historic assets and all false admission flags. No field forecast or city-wide flood extent is admitted. Cleanup retention is disabled. Output inspection and interactive creation return counts/samples rather than unbounded ID arrays; retrieve all IDs using model_list_objects. Read resource families with read_swmm_resource. Interleave status between intentional failures for hosts with a failure circuit breaker.')

ORIGINAL_TOOLS=['model_inspect','model_list_objects','simulation_run','output_inspect','simulation_create','simulation_start',
    'simulation_observe','simulation_step','simulation_stop','simulation_save_hotstart','simulation_close','output_query_series',
    'output_query_snapshot','run_summary','simulation_run_start','simulation_task_status','simulation_task_cancel','run_cleanup']
def invoke_original(function,*args,**kwargs):
    try:return function(*args,**kwargs)
    except PyswmmMcpError as exc:raise ToolError(str(exc)) from exc


def run_uris(run_id):
    return {kind:f'pyswmm://runs/{run_id}/{kind}' for kind in ['summary','report','output']}


def original_tool(function):
    @functools.wraps(function)
    def guarded(*args,**kwargs):
        result=invoke_original(function,*args,**kwargs)
        if function.__name__=='simulation_run':result={**result,'resource_uris':run_uris(result['run_id'])}
        if function.__name__=='simulation_run_start':result={**result,'resource_uri':f"pyswmm://tasks/{result['task_id']}/status"}
        return result
    guarded.__signature__=inspect.signature(function,eval_str=True)
    guarded.__annotations__=typing.get_type_hints(function,include_extras=True)
    return guarded


for name in ORIGINAL_TOOLS:
    if name not in {'output_inspect','simulation_create','output_query_series','output_query_snapshot'}:mcp.tool()(original_tool(getattr(upstream,name)))
for uri,name,fn,mime in [
    ('pyswmm://models','model-list',upstream.models_resource,'application/json'),
    ('pyswmm://runtime/status','runtime-status',upstream.runtime_status_resource,'application/json'),
    ('pyswmm://runs/{run_id}/summary','run-summary',upstream.run_summary_resource,'application/json'),
    ('pyswmm://sessions/{session_id}/status','session-status',upstream.session_status_resource,'application/json'),
    ('pyswmm://tasks/{task_id}/status','simulation-task-status',upstream.simulation_task_status_resource,'application/json'),
    ('pyswmm://runs/{run_id}/report','run-report',upstream.run_report_resource,'text/plain'),
    ('pyswmm://runs/{run_id}/output','output-metadata',upstream.output_metadata_resource,'application/json')]:
    mcp.resource(uri,name=name,mime_type=mime)(fn)


def compact(value):
    """Bound original metadata arrays without changing the solver or stored run."""
    value=dict(value)
    for key in ['nodes','links','subcatchments','outfalls','raingages','lid_controls']:
        if isinstance(value.get(key),list):
            items=value.pop(key);value[key+'_count']=len(items);value[key+'_sample']=items[:5]
    if isinstance(value.get('manifest'),dict):value['manifest']=compact(value['manifest'])
    return value


@mcp.tool()
def output_inspect(output_path:str)->dict:
    """Original output inspection with bounded ID counts/samples; complete IDs via model_list_objects. Binary output remains on disk."""
    return compact(invoke_original(upstream.output_inspect,output_path))


@mcp.tool()
def simulation_create(input_path:str,hotstart_path:str|None=None)->dict:
    """Original process-isolated interactive create/hotstart with bounded manifest counts/samples. Use the separate inspection.inp for control experiments."""
    result=compact(invoke_original(upstream.simulation_create,input_path,hotstart_path))
    return {**result,'resource_uri':f"pyswmm://sessions/{result['session_id']}/status"}


OutputAttribute=Literal[tuple(sorted({key for attributes in OUTPUT_ATTRIBUTES.values() for key in attributes}))]


def validate_output_attributes(object_type,attributes):
    allowed=OUTPUT_ATTRIBUTES.get(object_type,{})
    if any(a not in allowed for a in attributes):
        raise ToolError(f'Allowed {object_type} binary output attributes: {", ".join(allowed)}. Live flooding is called flooding_loss in binary output queries.')


@mcp.tool()
def output_query_series(output_path:str,object_type:Literal['node','link','subcatchment','system'],
        object_id:Annotated[str,Field(min_length=1,max_length=128)],attribute:OutputAttribute,
        start_time:str|None=None,end_time:str|None=None,max_points:Annotated[int,Field(ge=2,le=2000)]=500)->dict:
    """Original bounded binary output query. Allowed fields are advertised by swmm_status and the schema. Node overflow rate is flooding_loss; flooding belongs to live observations. Copy a returned artifact output path exactly; system object ID is system. Points are sampled rates/depths, not cumulative overflow volume."""
    validate_output_attributes(object_type,[attribute])
    return invoke_original(upstream.output_query_series,output_path,object_type,object_id,attribute,start_time,end_time,max_points)


@mcp.tool()
def output_query_snapshot(output_path:str,object_type:Literal['node','link','subcatchment','system'],
        object_ids:Annotated[list[str],Field(min_length=1,max_length=100)],
        attributes:Annotated[list[OutputAttribute],Field(min_length=1,max_length=16)],target_time:str)->dict:
    """Original bounded snapshot at/before a model-local report time. Use schema-advertised binary fields: node depth/head/flooding_loss (not live flooding), link flow, subcatchment rainfall, system outfall_flow. Full baseline outputs span 72 hours; inspection outputs only five minutes. Copy actual output paths and source IDs from results."""
    validate_output_attributes(object_type,attributes)
    return invoke_original(upstream.output_query_snapshot,output_path,object_type,object_ids,attributes,target_time)


@mcp.tool()
def swmm_status()->dict:
    """Discover cities, exact method, original runtime, licenses and pending qualification."""
    return data.status()


@mcp.tool()
def harvest_swmm_data(city:str,mode:str='snapshot')->dict:
    """Restore exact licensed sources, or reharvest pinned original publishers in a fresh workspace. No inferred pipes or synthetic rain."""
    return data.harvest(city,mode)


@mcp.tool()
def read_swmm_source(city:str,name:str='manifest.json',offset:int=0,limit:int=8000)->dict:
    """Page complete source manifest, requests, rights, recipe or original INP at ≤12000 characters. Raw SHA identifies original bytes; text may normalize decoding."""
    return data.read_source(city,name,offset,limit)


@mcp.tool()
def prepare_swmm_case(city:str)->dict:
    """Verify sources; bind largest complete observed August 2018 day with 24h warm-up/cool-down. Preserve source physics; declare all edits including 13 zero-area Tuindorp NaNs. Create baseline, diameter75 and separate five-minute inspection inputs."""
    return engine.prepare(city)


@mcp.tool()
def inspect_swmm_case(city:str)->dict:
    """Read quality, source IDs, units, window and deterministic target; no simulation implied."""
    folder=engine.prepared(city);s=engine.sections((folder/'baseline.inp').read_text());q=json.loads((folder/'quality.json').read_text())
    return {'quality':q,'inspection_ids':{'node':q['target']['from_node'],'link':q['target']['conduit_id'],
        'outfall':s['OUTFALLS'][0][0],'subcatchment':s['SUBCATCHMENTS'][0][0],'raingage':s['RAINGAGES'][0][0]},
        'input_paths':{n:city+'/'+n+'.inp' for n in ['baseline','capacity75','inspection']},'quality_resource_uri':f'swmm://cities/{city}/quality'}


@mcp.tool()
def run_swmm_scenario(city:str,scenario:str)->dict:
    """Execute a full 72-hour baseline or capacity75 through original PySWMM MCP isolated batch; retain native report/output and all node/outfall rows. Diameter75 is a hypothetical geometry loss, not observed blockage or literal sediment depth."""
    if scenario not in {'baseline','capacity75'}:raise ValueError('Choose baseline or capacity75')
    engine.prepared(city)
    result=upstream.simulation_run(city+'/'+scenario+'.inp',300)
    if upstream.run_summary(result['run_id'])['completion_status']!='COMPLETED':raise ValueError('Native batch not complete')
    full=engine.bind_run(city,scenario,result)
    # Detailed transformations remain available in inspect_swmm_case and summary pages.
    return {**{k:v for k,v in full.items() if k!='quality'},'resource_uris':run_uris(result['run_id'])}


@mcp.tool()
def compare_swmm_runs(city:str,baseline_run_id:str,scenario_run_id:str)->dict:
    """Compare every original node, ≥10 m³ reported overflow threshold and newly crossing IDs in complete comparison.csv. Preserve zero/rounded values, ponding and continuity limits."""
    return engine.compare(city,baseline_run_id,scenario_run_id)


@mcp.tool()
def swmm_overflow_screen(city:str,baseline_run_id:str,scenario_run_id:str,threshold_m3:StrictInt=10)->dict:
    """Review all nodes listed in either flooding report after baseline and capacity75 municipal runs.
    Compare displayed volumes at a positive whole-m³ threshold, durations and peak rates. Null means
    unlisted. Read-only sensitivity check. Does not change the 10 m³ study or estimate surface extent."""
    return overflow.review(city,baseline_run_id,scenario_run_id,threshold_m3)


@mcp.tool()
def read_swmm_artifact(run_id:str,name:str,offset:int=0,limit:int=8000)->dict:
    """Read complete municipal CSV/JSON in ≤12000-character pages; follow next_offset until null. No arbitrary paths."""
    return engine.artifact(run_id,name,offset,limit)


def original_resource(uri):
    quality=re.fullmatch(r'swmm://cities/(odense|utrecht)/quality',uri)
    if quality:return quality_resource(quality.group(1))
    if uri=='pyswmm://models':return upstream.models_resource()
    if uri=='pyswmm://runtime/status':return upstream.runtime_status_resource()
    m=re.fullmatch(r'pyswmm://(runs|sessions|tasks)/([A-Za-z0-9_-]{1,128})/(summary|status|report|output)',uri)
    if not m:raise ValueError('Use an advertised original resource URI with a returned ID')
    group,identifier,kind=m.groups()
    if group=='runs' and not re.fullmatch(r'[a-f0-9]{32}',identifier):raise ValueError('Invalid run ID')
    calls={('runs','summary'):upstream.run_summary_resource,('runs','report'):upstream.run_report_resource,
        ('runs','output'):upstream.output_metadata_resource,('sessions','status'):upstream.session_status_resource,
        ('tasks','status'):upstream.simulation_task_status_resource}
    if (group,kind) not in calls:raise ValueError('Unknown original resource family')
    return calls[(group,kind)](identifier)


@mcp.tool()
def read_swmm_resource(uri:str,offset:int=0,limit:int=8000)->dict:
    """Page the seven original MCP resource families and swmm://cities/{city}/quality. Copy exact returned resource URIs. Reports are text; output resources are binary metadata, not binary bytes. Binary output metadata needs a free worker, so query before opening live sessions."""
    if type(offset)!=int or offset<0 or type(limit)!=int or not 1<=limit<=12000:raise ValueError('offset >=0; limit 1..12000')
    try:value=original_resource(uri)
    except (ValueError,PyswmmMcpError) as exc:
        raise ToolError(str(exc)+'. Copy an exact returned resource_uri/resource_uris value. Static URIs: pyswmm://models and pyswmm://runtime/status; municipal quality: swmm://cities/{city}/quality.') from exc
    text=value if isinstance(value,str) else json.dumps(value,sort_keys=True,allow_nan=False)
    if offset>len(text):raise ValueError('Offset beyond resource')
    end=min(offset+limit,len(text))
    import hashlib
    return {'uri':uri,'offset':offset,'characters':len(text),'text_sha256':hashlib.sha256(text.encode()).hexdigest(),
        'next_offset':end if end<len(text) else None,'text':text[offset:end]}


@mcp.resource('swmm://cities/{city}/quality',name='municipal-quality',mime_type='application/json')
def quality_resource(city:str)->dict:
    folder=engine.prepared(city);return json.loads((folder/'quality.json').read_text())


@mcp.prompt()
def municipal_drainage_review(city:str)->str:
    data.config(city)
    return f'For {city}, restore sources, prepare and inspect quality. Execute baseline and capacity75; compare every node and read full CSV pages. Separately exercise original inspection, output, interactive/hotstart, asynchronous task/cancellation and resources. Review exact reported ≥10 m³ crossings, native continuity, hourly regional rain and historical assets. Keep forecast_admitted, calibration_revalidated and product_qualified false. Never infer 2D extent, damage, exposure or current system condition.'


def main():
    # Service.shutdown owns all spawned native workers. Container stop delivers
    # SIGTERM to this Python PID 1; avoid leaving a detached simulation behind.
    def terminate(signum,frame):raise SystemExit(128+signum)
    signal.signal(signal.SIGTERM,terminate)
    try:mcp.run()
    finally:
        if upstream._service is not None:upstream._service.shutdown()
