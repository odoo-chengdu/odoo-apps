/** @odoo-module **/
import {registry} from "@web/core/registry";
import {formView} from "@web/views/form/form_view";
import {FormController} from "@web/views/form/form_controller";
import { FormCompiler } from "@web/views/form/form_compiler";
import { FormRenderer } from '@web/views/form/form_renderer';
import {createElement} from "@web/core/utils/xml";
import { useBus, useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

import {Flow} from './flow';

class Renderer extends FormRenderer{
    setup(){
        super.setup()
        this.state.showFlowDiagram = false;
        useBus(this.env.bus, "toggle_flow_diagram", this._onToggleFlowDiagram.bind(this));
    }

    _onToggleFlowDiagram({detail:{force}}){
        if(force !== undefined){
            this.state.showFlowDiagram = force;
        }
        else{
            this.state.showFlowDiagram = !this.state.showFlowDiagram;
        }
    }
}

Renderer.components = {
    ...FormRenderer.components,
    Flow,
}

class Compiler extends FormCompiler {
    setup() {
        super.setup();
        this.compilers.push(
            {selector: "div.flow", fn: this.compileFlow},
        );
    }

    compileFlow(el, params) {
        el.removeAttribute("class");
        const flow = createElement("Flow");
        flow.setAttribute("record", `__comp__.props.record.data`);
        flow.setAttribute('t-if', '__comp__.state.showFlowDiagram')
        return flow
    }
}


class Controller extends FormController {
    setup() {
        super.setup()
        useBus(this.env.bus, "flow_close", this._onFlowClose.bind(this));
        useBus(this.env.bus, "flow_start_edit", this._onFlowStartEdit.bind(this));
        useBus(this.env.bus, "flow_publish", this._onFlowPublish.bind(this));
        this.orm = useService("orm");
        this.notification = useService("notification");
    }

    async _reloadKeepDiagram() {
        await this.model.root.load();
        this.model.notify();
        this._toggleFlowDiagram(true);
    }

    // 流程图上「开始修改」：流程转为草稿后进入编辑模式
    async _onFlowStartEdit() {
        const record = this.model.root;
        if (!record.resId) return;
        try {
            await this.orm.call('web.approval.flow', 'action_draft', [[record.resId]]);
        } catch (e) {
            const msg = (e && e.data && e.data.message) || '';
            this.notification.add(msg.includes('unfinished') ? _t("This flow still has unfinished approvals and cannot be edited yet. Please complete them first.") : _t("Cannot start editing: %s", msg), {type: 'warning'});
            return;
        }
        await this._reloadKeepDiagram();
        this.notification.add(_t("Edit mode enabled. Click a node to change its approval settings, then click \"Save and Activate\" when finished."), {type: 'info'});
    }

    // 流程图上「保存并启用」：确认流程，恢复为使用中
    async _onFlowPublish() {
        const record = this.model.root;
        if (!record.resId) return;
        try {
            await this.orm.call('web.approval.flow', 'action_confirm', [[record.resId]]);
        } catch (e) {
            const msg = (e && e.data && e.data.message) || '';
            this.notification.add(_t("Activation failed: %s", msg), {type: 'danger'});
            return;
        }
        await this._reloadKeepDiagram();
        this.notification.add(_t("The flow has been saved and activated and can be used for approvals."), {type: 'success'});
    }
    // 重写，拦截显示流程图
    async beforeExecuteActionButton(clickParams) {
        const record = this.model.root;
        if (clickParams.name === 'action_toggle_flow_diagram') {
            if (!record.data.id) {
                this.notification.add(_t("The flow has not been saved yet. Choose the approval model, enter a name, click Save, and then click \"Flow Diagram\"."), {type: 'warning', sticky: true});
                return false;
            }
            this._toggleFlowDiagram()
            return false
        }
        return super.beforeExecuteActionButton(...arguments);
    }

    // 重写，隐藏流程图
    async create() {
        this._toggleFlowDiagram(false)
        await super.create()
    }

    // 重写，隐藏流程图
    async onPagerUpdate(){
        this._toggleFlowDiagram(false)
        await super.onPagerUpdate(...arguments)
    }

    // 切换流程图显示
    _toggleFlowDiagram(force){
        this.env.bus.trigger('toggle_flow_diagram', {force})
    }

    // 流程图关闭，重新加载数据
    async _onFlowClose({detail: {changed}}){
        this._toggleFlowDiagram(false)
        if(changed){
            await this.model.root.load()  // 重新加载数据
            this.model.notify();
        }

    }
}

export const FlowFormView = {
    ...formView,
    Controller,
    Renderer,
    Compiler
};

registry.category("views").add("FlowFormView", FlowFormView);