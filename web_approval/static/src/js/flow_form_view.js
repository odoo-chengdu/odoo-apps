/** @odoo-module **/
import {registry} from "@web/core/registry";
import {formView} from "@web/views/form/form_view";
import {FormController} from "@web/views/form/form_controller";
import { FormCompiler } from "@web/views/form/form_compiler";
import { FormRenderer } from '@web/views/form/form_renderer';
import {createElement} from "@web/core/utils/xml";
import { useBus } from "@web/core/utils/hooks";

import {Flow} from './flow';

class Renderer extends FormRenderer{
    setup(){
        super.setup()
        this.state.showFlowDiagram = false;
        useBus(this.env.bus, "toggle_flow_diagram", this._onToggleFlowDiagram);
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
        useBus(this.env.bus, "flow_close", this._onFlowClose);
    }
    // 重写，拦截显示流程图
    async beforeExecuteActionButton(clickParams) {
        const record = this.model.root;
        if (clickParams.name === 'action_toggle_flow_diagram' && record.data.id) {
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