"""Real visible UI actions, independent browser accounts, native data and receipt."""
import json,sys,time,uuid
from decimal import Decimal
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from browser_support import BrowserLab
from rwe.bootstrap import start_stack,stop_stack
from rwe.ptds_node import now,digest
from rwe.dependencies import project_code_digest
from playwright.sync_api import expect

def main():
    runtime=ROOT/".runtime"/("SYN-P4-ui-"+uuid.uuid4().hex[:8]);runtime.mkdir(parents=True)
    doc=json.loads((ROOT/"config.synthetic.json").read_text(encoding="utf-8"));doc.update(run_id=runtime.name,runtime_root=str(runtime))
    config=runtime/"config.json";config.write_text(json.dumps(doc,indent=2),encoding="utf-8")
    receipt={"P4":"FAIL","G2":"NOT_RUN","run_id":runtime.name,"generated_at":now(),"code_digest":project_code_digest(ROOT),"checks":[],"screenshots":[]}
    lab=None
    def check(name,value):
        receipt["checks"].append({"id":name,"status":"PASS" if value else "FAIL"})
        if not value:raise AssertionError(name)
    def page(name):return lab.sessions[name]["page"]
    def nav(name,section,title):
        p=page(name);p.locator('nav a[href="#'+section+'"]').click();p.get_by_role('heading',name=title,exact=True).wait_for()
        expect(p.locator('#main')).to_have_attribute('aria-busy','false')
        return p
    def click(name,label,*,expected_error=False):
        p=page(name);p.get_by_role("button",name=label,exact=True).click()
        expect(p.locator('#notice')).not_to_have_text('正在处理…',timeout=45000)
        failed=p.locator('#notice').evaluate("e=>e.classList.contains('error')")
        if failed!=expected_error:raise AssertionError("UI_ACTION_"+label+"_"+p.locator('#notice').inner_text())
    def shot(name,label,width=1280,height=800):
        p=page(name);p.set_viewport_size({"width":width,"height":height});p.wait_for_timeout(100)
        path=runtime/(label+'.png');p.screenshot(path=str(path),full_page=False)
        receipt["screenshots"].append(str(path.relative_to(ROOT)))
        check(label+"_no_horizontal_overflow",p.evaluate('document.documentElement.scrollWidth<=innerWidth'))
    try:
        print('P4 UI: starting isolated actual services',flush=True);start_stack(config,'P4');lab=BrowserLab(runtime)
        for name in ['researcher','resource','reviewer','audience']:
            lab.login(name);page(name).on('dialog',lambda d:d.accept())
        p=page('researcher');p.get_by_role('heading',name='问题与方案',exact=True).wait_for()
        check('page_identity',p.title()=='合成研究工作台 · RWE Lab' and p.url==lab.origin+'/')
        check('not_blank_and_no_overlay',p.locator('nav a').count()==5 and not p.locator('vite-error-overlay').count())
        lab.call('researcher','/rwe/v1/directory?diagnosis=rare',status=403)
        lab.call('reviewer','/rwe/v1/my-observations',status=403)
        lab.call('audience','/rwe/v1/audit?scope=all',status=403)
        knowledge=lab.call('audience','/rwe/v1/knowledge')
        check('knowledge_and_discovery_not_data_bypasses',knowledge['contains_observations'] is False)
        p.locator('#question').fill('先测试不支持的因果分析');p.locator('#template').select_option('unsupported');click('researcher','AI 替身草拟',expected_error=True)
        check('unsupported_not_silently_substituted',p.get_by_role('button',name='确认并创建方案',exact=True).is_disabled())
        for i in range(1,25):
            name=f'p{i:02}';lab.login(name);page(name).on('dialog',lambda d:d.accept());nav(name,'data','我的数据与授权');click(name,'确认导入合成夹具')
            check('visible_native_import_'+str(i),'6 条原生观测' in page(name).locator('#main').inner_text())
            if i<=4:click(name,'启用此规则')
            if i%8==0:print(f'P4 UI: {i}/24 owners imported via visible controls',flush=True)
        nav('p01','questions','问题与方案');check('data_owner_can_also_research',page('p01').locator('#question').is_visible())
        nav('p01','data','我的数据与授权');click('p01','查看自己的观测与来源');check('source_rows_visible_to_owner',page('p01').locator('#observations tbody tr').count()==6)
        p=page('researcher');p.locator('#question').fill('获准合成主体六次 AST 个人均值的总体均值是多少？');p.locator('#template').select_option('subject-mean/1')
        click('researcher','AI 替身草拟');check('fixture_unconfirmed_visible','AI 固定替身 · 未确认' in p.locator('#draft').inner_text());shot('researcher','questions-desktop')
        click('researcher','确认并创建方案');p.locator('details[data-study] summary').click();click('researcher','发送授权申请')
        for i in [*range(5,17),*range(21,25)]:
            name=f'p{i:02}';nav(name,'data','我的数据与授权');click(name,'刷新')
            click(name,'反提案：仅内部' if i<=8 else ('拒绝' if 13<=i<=16 else '接受'))
        nav('p17','data','我的数据与授权');click('p17','刷新');check('no_response_separate','待回应' in page('p17').locator('#main').inner_text())
        nav('resource','resources','资源承诺');click('resource','接受资源条件')
        nav('researcher','tasks','研究进度');click('researcher','创建受控任务');check('ready_visible','已冻结，可执行' in page('researcher').locator('#main').inner_text())
        click('researcher','启动计算');deadline=time.monotonic()+60
        while '结果隔离，未交付' not in page('researcher').locator('#main').inner_text():
            if time.monotonic()>deadline:raise AssertionError('UI_TASK_TIMEOUT')
            page('researcher').wait_for_timeout(200);click('researcher','刷新')
        check('quarantined_no_value','121.833' not in page('researcher').locator('#main').inner_text())
        nav('reviewer','tasks','研究进度');click('reviewer','读取授权汇总进行复核');check('reviewer_only_aggregate','121.833' in page('reviewer').locator('#main').inner_text());click('reviewer','复核接受')
        click('researcher','刷新');click('researcher','准备放行')
        first=page('researcher').evaluate('window.rweTasks[0].release')
        click('researcher','准备放行');second=page('researcher').evaluate('window.rweTasks[0].release')
        check('explicit_permit_renewal_same_release_new_revision',first['release_id']==second['release_id'] and second['revision']>first['revision'])
        shot('researcher','task-release-desktop');click('researcher','提交放行')
        nav('audience','results','结果与审计');click('audience','读取已获准交付')
        received=page('audience').evaluate('window.rweDelivery');actual=received['artifact']
        check('independent_received_answer',actual['subject_count']==12 and Decimal(actual['subject_sum'])==Decimal(1462) and abs(Decimal(actual['mean'])-Decimal(731)/6)<Decimal('1e-9'))
        (runtime/'actual-ui-received.json').write_text(json.dumps(received,ensure_ascii=False,indent=2),encoding='utf-8')
        click('audience','核对并确认收件');check('ack_visible','已确认收件' in page('audience').locator('#main').inner_text());shot('audience','received-desktop');shot('audience','received-mobile',390,844)
        check('protocol_and_summary_actual_materials_received',received['materials_hash']==digest(received['materials']) and received['materials']['protocol']['question']=='获准合成主体六次 AST 个人均值的总体均值是多少？')
        nav('p21','data','我的数据与授权');click('p21','刷新');click('p21','撤回此许可');check('truthful_revoke_visible','不召回已交付副本' in page('p21').locator('#notice').inner_text())
        check('no_page_runtime_errors',not lab.errors)
        receipt.update(P4='PASS',browser_version=lab.browser.version,ui_received_file=str((runtime/'actual-ui-received.json').relative_to(ROOT)),
            delivery_id=received['delivery_id'],result_hash=received['result_hash'],browser_fallback='Browser plugin not available; locked Playwright with installed Edge',
            viewports=['1280x800','390x844'],real_ai='NOT_RUN',fixture_ai='PASS',all_business_mutations='visible UI controls using the same public APIs; no direct database edits')
    except Exception as error:
        receipt['error_type']=type(error).__name__
        detail=str(error)
        if lab:
            for password in lab.passwords.values():detail=detail.replace(password,'[REDACTED]')
        receipt['diagnostic']=detail[:1200]
        if isinstance(error,AssertionError):receipt['failed_check']=str(error)
        if lab:
            try:shot('researcher','failure')
            except Exception:pass
    finally:
        if lab:lab.close()
        receipt['stop']=stop_stack(config);receipt['completed_at']=now()
        if any(v=='UNKNOWN_STOP' for v in receipt['stop'].values()):receipt['P4']='FAIL'
        for path in [runtime/'p4-ui-receipt.json',ROOT/'artifacts'/'p4-receipt.json']:path.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(receipt,ensure_ascii=False,indent=2));return 0 if receipt['P4']=='PASS' else 1
if __name__=='__main__':sys.exit(main())
