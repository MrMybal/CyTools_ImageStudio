"""Complete operation access for standalone users; no UI imports in the runtime."""
import json
from pathlib import Path
import sys
from concurrent.futures import ThreadPoolExecutor

class Panel:
    def __init__(self,runtime,principal=None):
        self.runtime=runtime;self.index=0;self.drafts={};self.job=None;self.message='';self.frames=0
        self.test='--ui-test-advanced' in sys.argv;self.future=None;self.executor=ThreadPoolExecutor(max_workers=1)
        if runtime is not None:
            from cytools_core.transports.api import LocalClient
            from model_options_ui import submit_exact
            self.submit=lambda *args,**kwargs:submit_exact(runtime,*args,**kwargs)
            self.principal=principal or runtime.authenticate(runtime.create_client('Standalone advanced')['token'])
            self.client=LocalClient(runtime,self.principal);self.session=runtime.create_session(self.principal, temporary=False)['sessionId']
            from ui_common import journal
            journal.bind(runtime,self.principal)
    def state(self):
        operation=self.runtime.descriptor['operations'][self.index]
        if operation['id'] not in self.drafts:
            defaults={k:v['default'] for k,v in operation['inputSchema'].get('properties',{}).items() if 'default' in v}
            self.drafts[operation['id']]={'text':json.dumps(defaults,indent=2),'backend':'','model':'','priority':3,'queue':'','execution':'','path':''}
        return operation,self.drafts[operation['id']]
    def payload(self):
        operation,state=self.state()
        from cytools_core import validate_parameters
        return validate_parameters(json.loads(state['text']),operation['inputSchema'])
    def restore(self,value):
        self.index=next(i for i,o in enumerate(self.runtime.descriptor['operations']) if o['id']==value['operationId'])
        _,state=self.state();state.update(text=json.dumps(value['parameters'],indent=2,ensure_ascii=False),backend=value.get('backendId',''),model=value.get('modelId',''))
        for key in ('priority','queue','execution'):
            if key in value.get('uiState',{}).get('invocation',{}):state[key]=value['uiState']['invocation'][key]
    def draw_tab(self):
        from ui_common import raw,label
        ui=raw();opened,_=ui.begin_tab_item(label('Advanced operations'),flags=ui.TabItemFlags_.set_selected if self.test else 0)
        if not opened:return
        try:self.draw_body()
        finally:ui.end_tab_item()
    def draw_body(self):
        """The panel content, usable inside a tab or a CyUI page."""
        from imgui_bundle import imgui as ui
        import cyui
        import studio_layout as layout
        from ui_common import label,tr,ROOT,current_recipe
        FILL=layout.FLT_MIN
        try:
            self.frames+=1
            if self.runtime is None:cyui.callout('warning',tr('Runtime unavailable'));return
            if self.future and self.future.done():
                try:self.message=json.dumps(self.future.result(),indent=2,ensure_ascii=False)
                except Exception as exc:self.message=str(exc)
                self.future=None
            if self.job:self.job=self.runtime.get_job(self.principal,self.job['jobId'])
            operations=[o['id'] for o in self.runtime.descriptor['operations']]
            with layout.card('##adv-operation','Operation'):
                with layout.form('##adv-op-form') as table:
                    if table:
                        layout.row('Operation')
                        self.index=layout.choose('adv-op',self.index,list(range(len(operations))),operations)
                operation,state=self.state()
                cyui.space(2)
                layout.wrapped(operation.get('description',''),cyui.palette().textDim)
                cyui.space(4)
                if cyui.icon_text_button(layout.glyph('copy'),label('Copy operation contract'),'ghost'):ui.set_clipboard_text(json.dumps(operation,indent=2,ensure_ascii=False))
                ui.same_line()
                if cyui.icon_text_button(layout.glyph('import_file'),label('Import current form'),'ghost'):self.restore(current_recipe());operation,state=self.state()
            with layout.section('adv-schema','Full input and output schemas') as opened:
                if opened:
                    with cyui.scoped_font(cyui.mono_font()):
                        ui.input_text_multiline('##contract',json.dumps(operation,indent=2,ensure_ascii=False),ui.ImVec2(-FILL,layout.dp(200)),flags=ui.InputTextFlags_.read_only)
            with layout.card('##adv-params','Parameters JSON'):
                layout.hint(tr('All declared parameters are available here. This JSON takes precedence over the simplified form and model preferences.'))
                cyui.space(4)
                with cyui.scoped_font(cyui.mono_font()):
                    _,state['text']=ui.input_text_multiline('##params',state['text'],ui.ImVec2(-FILL,layout.dp(220)))
            priorities=['Interactive','Critical','High','Normal','Background','Low']
            with layout.card('##adv-invocation','Invocation'):
                with layout.form('##adv-invocation-form') as table:
                    if table:
                        layout.row('Backend ID');state['backend']=layout.text_input('backend',state['backend'],'Default')
                        layout.row('Model ID');state['model']=layout.text_input('model',state['model'],'Default')
                        layout.row('Priority');state['priority']=layout.choose('priority',state['priority'],list(range(len(priorities))),[tr(p) for p in priorities])
                        layout.row('Queue timeout (seconds)');state['queue']=layout.text_input('queue',state['queue'],'Default')
                        layout.row('Execution timeout (seconds)');state['execution']=layout.text_input('execution',state['execution'],'Default')
                cyui.space(6)
                with cyui.scoped_disabled(self.future is not None):
                    if cyui.icon_text_button(layout.glyph('check'),label('Validate and estimate'),'outline'):
                        self.future=self.executor.submit(self.client.call,'CanRun',operationId=operation['id'],parameters=self.payload(),backendId=state['backend'],modelId=state['model'])
                ui.same_line()
                active=self.job and self.job['state'] not in ('Completed','Cancelled','Failed')
                with cyui.scoped_disabled(bool(active)):
                    if cyui.icon_text_button(layout.glyph('play'),label('Run exact parameters'),'primary'):
                        options={key:float(state[field]) for key,field in (('queue_timeout','queue'),('execution_timeout','execution')) if state[field].strip()}
                        self.job=self.submit(self.principal,self.session,operation['id'],self.payload(),backend_id=state['backend'],model_id=state['model'],priority=priorities[state['priority']],**options)
                        self.message=json.dumps(self.job,indent=2,ensure_ascii=False)
                if active:
                    ui.same_line()
                    if cyui.danger_button(label('Cancel')):self.runtime.cancel(self.principal,self.job['jobId'])
            with layout.card('##adv-config','Exact configuration'):
                with layout.form('##adv-config-form') as table:
                    if table:
                        layout.row('Configuration path');state['path']=layout.text_input('path',state['path'],'data/configurations/<operation>-advanced.json')
                if cyui.icon_text_button(layout.glyph('save'),label('Save exact configuration'),'outline'):
                    from generation_config import recipe,save
                    path=Path(state['path']) if state['path'] else ROOT/'data/configurations'/(operation['id']+'-advanced.json')
                    save(path,recipe(self.runtime.descriptor,operation['id'],self.payload(),backend=state['backend'],model=state['model'],ui_state={'invocation':{k:state[k] for k in ('priority','queue','execution')}}))
                    state['path']=str(path);self.message=str(path)
                ui.same_line()
                with cyui.scoped_disabled(not state['path'].strip()):
                    if cyui.icon_text_button(layout.glyph('open_file'),label('Load configuration'),'ghost'):
                        from generation_config import load
                        self.restore(load(state['path'],self.runtime.descriptor))
            if self.job:
                tone={'Completed':'success','Failed':'error','Cancelled':'warning'}.get(self.job['state'],'info')
                with layout.card('##adv-job','Job',tone):
                    cyui.badge(tr(self.job['state']),tone);ui.same_line()
                    if cyui.icon_text_button(layout.glyph('copy'),label('Copy job and outputs'),'ghost'):ui.set_clipboard_text(json.dumps(self.job,indent=2,ensure_ascii=False))
                    with cyui.scoped_font(cyui.mono_font()):
                        ui.input_text_multiline('##job',json.dumps(self.job,indent=2,ensure_ascii=False),ui.ImVec2(-FILL,layout.dp(180)),flags=ui.InputTextFlags_.read_only)
            if self.message:
                with layout.card('##adv-result','Result'):
                    with cyui.scoped_font(cyui.mono_font()):
                        ui.input_text_multiline('##result',self.message,ui.ImVec2(-FILL,layout.dp(140)),flags=ui.InputTextFlags_.read_only)
        except Exception as exc:self.message=str(exc)
    def close(self):
        self.executor.shutdown(wait=True,cancel_futures=True)
        if self.runtime is not None:
            try:self.runtime.close_session(self.principal,self.session)
            except Exception:pass
