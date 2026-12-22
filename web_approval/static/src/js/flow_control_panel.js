/** @odoo-module **/

import {Component, useState} from "@odoo/owl";
import {useBus, useService} from "@web/core/utils/hooks";

export default class FlowControlPanel extends Component {
    setup() {
        super.setup()

        this.orm = useService("orm");
        this.state = useState({showSave: false})  // 显示保存按钮
        this.saved = false;  // 是否已保存过
        useBus(this.env.bus, "show_graph_save", this._onShowGraphSave);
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

    _onClose() {
        this.env.bus.trigger('flow_close', {changed: this.saved})
    }
}

FlowControlPanel.template = 'web_approval.FlowControlPanel'

FlowControlPanel.props = {
    flow_id: {type: Number, optional: true}
}
