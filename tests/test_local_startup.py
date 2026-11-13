"""Startup control tests mock health and process creation, never load BGE."""
import json
from pathlib import Path
import shutil
import subprocess

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/'Start-Local.ps1'
PWSH=shutil.which('pwsh') or shutil.which('powershell')
READY="@{status='ready';model='BAAI/bge-reranker-v2-m3';revision='953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e'}"


def run(code):
    assert SCRIPT.is_file(),'Coordinated local startup entry is missing'
    prefix=". '"+str(SCRIPT).replace("'","''")+"' -LibraryOnly\n"
    p=subprocess.run([PWSH,'-NoProfile','-NonInteractive','-Command',prefix+code],cwd=ROOT,
        capture_output=True,text=True,encoding='utf-8',timeout=15)
    assert p.returncode==0,p.stderr
    return json.loads(p.stdout)


def test_startup_script_parses_without_loading_or_starting_models():
    result=run("$t=$null;$e=$null;[System.Management.Automation.Language.Parser]::ParseFile('"+str(SCRIPT).replace("'","''")+"',[ref]$t,[ref]$e)|Out-Null;@{errors=$e.Count}|ConvertTo-Json -Compress")
    assert result['errors']==0


def test_check_only_requires_app_bge_and_adapter_ready():
    result=run("function Get-LocalJson($Uri){if($Uri.EndsWith('/healthz') -and $Uri.Contains(':8000')){return @{status='ok'}};return "+READY+"}\nfunction Start-Process{throw 'unexpected launch'}\nStart-LocalServices -CheckOnly | ConvertTo-Json -Compress")
    assert result['ready'] is True and result['bge_ready'] is True and result['app_bge_ready'] is True


def test_web_ready_alone_is_not_a_ready_scoring_workbench():
    result=run("function Get-LocalJson($Uri){if($Uri.Contains(':8000') -and $Uri.EndsWith('/healthz')){return @{status='ok'}};return $null}\nfunction Start-Process{throw 'unexpected launch'}\nStart-LocalServices -CheckOnly | ConvertTo-Json -Compress")
    assert result['web_ready'] is True and result['ready'] is False and result['bge_ready'] is False


def test_existing_healthy_services_are_reused_without_process_replacement(tmp_path):
    result=run("$script:LocalProjectRoot='"+str(tmp_path).replace("'","''")+"'\nfunction Get-LocalJson($Uri){if($Uri.EndsWith('/healthz') -and $Uri.Contains(':8000')){return @{status='ok'}};return "+READY+"}\nfunction Start-Process{throw 'must reuse existing services'}\nStart-LocalServices | ConvertTo-Json -Compress")
    assert result['ready'] is True and result['started_services']==[]


def test_missing_services_start_bge_first_hidden_and_without_install(tmp_path):
    for path in ['.venv/Scripts/python.exe','outputs/bge-probe/.venv/Scripts/python.exe']:
        f=tmp_path/path;f.parent.mkdir(parents=True,exist_ok=True);f.touch()
    (tmp_path/'outputs/bge-probe/model').mkdir()
    code="""$script:LocalProjectRoot='ROOT'
$script:bgeUp=$false;$script:webUp=$false;$script:calls=@()
function Get-LocalJson($Uri){
 if($Uri.Contains(':8765')){if($script:bgeUp){return READY};return $null}
 if($Uri.EndsWith('/api/retrieval-status')){if($script:bgeUp -and $script:webUp){return READY};return $null}
 if($script:webUp){return @{status='ok'}};return $null
}
function Start-Process {param($FilePath,$ArgumentList,$WorkingDirectory,$WindowStyle,$RedirectStandardOutput,$RedirectStandardError,[switch]$PassThru)
 if($WindowStyle -ne 'Hidden'){throw 'visible helper window'}
 if(($ArgumentList -join ' ').Contains('bge_service.main')){$script:bgeUp=$true;$script:calls+=@('bge')}
 elseif(($ArgumentList -join ' ').Contains('uvicorn')){if(-not $script:bgeUp){throw 'app started before model readiness'};$script:webUp=$true;$script:calls+=@('web')}
 else{throw 'unexpected install or command'}
 return [pscustomobject]@{Id=123}
}
$result=Start-LocalServices;$result.started_services=@($script:calls);$result|ConvertTo-Json -Compress
""".replace('ROOT',str(tmp_path).replace("'","''")).replace('READY',READY)
    result=run(code)
    assert result['ready'] is True and result['started_services']==['bge','web']
