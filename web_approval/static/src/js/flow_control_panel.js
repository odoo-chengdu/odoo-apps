/** @odoo-module **/

import {Component, useProps, proxy} from "@odoo/owl";
import {useBus, useService} from "@web/core/utils/hooks";

export default class FlowControlPanel extends Component {
    props = useProps();  // Owl 3: props are exposed only through useProps
    setup() {
        super.setup()

        this.orm = useService("orm");
        this.state = proxy({showSave: false})  // 显示保存按钮
        this.saved = false;  // 是否已保存过
        useBus(this.env.bus, "show_graph_save", this._onShowGraphSave.bind(this));
    }

    _onShowGraphSave() {
        this.state.showSave = true
    }

    async _onSave() {
        const prom = new Promise((resolve) => {
            this.env.bus.trigger('graph_save', {callback: res => resolve(res)})
        })
        const [graphData] = await Promise.all([prom])

        // 返回新建节点的信息，数据结构[{id: graph_id, label}, ...]
        const newNodes = await this.orm.call('web.approval.flow', 'save_graph_data', [this.props.flow_id],
            {cells: graphData.cells})

        this.env.bus.trigger('graph_saved', {newNodes})

        this.state.showSave = false
        this.saved = true
    }

    _onStartEdit() {
        this.env.bus.trigger('flow_start_edit')
    }

    async _onPublish() {
        if (this.state.showSave) {
            await this._onSave()
        }
        this.env.bus.trigger('flow_publish')
    }

    _onClose() {
        this.env.bus.trigger('flow_close', {changed: this.saved})
    }
}

FlowControlPanel.template = 'web_approval.FlowControlPanel'

