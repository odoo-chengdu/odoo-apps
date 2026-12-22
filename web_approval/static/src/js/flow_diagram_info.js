/** @odoo-module **/
import {markRaw, Component, onWillStart, onWillUpdateProps, useProps, proxy} from "@odoo/owl";
import {useBus, useService} from '@web/core/utils/hooks';
import {registry} from "@web/core/registry";
import {Record} from "@web/model/record";
import {Field} from "@web/views/fields/field";
import { Domain } from "@web/core/domain";
import { parseXML } from "@web/core/utils/xml";
import { nbsp } from "@web/core/utils/strings";
import { extractFieldsFromArchInfo } from "@web/model/relational_model/utils";

const viewRegistry = registry.category("views");


class NodeInfoSave extends Component {
    props = useProps();  // Owl 3: props are exposed only through useProps
    setup() {
        super.setup()
        this.state = proxy({
            isDirty: false,
        });
        this.orm = useService("orm");
        this.notificationService = useService("notification");
        useBus(this.env.bus, "diagram_update", this._onUpdate.bind(this));
        this.values = JSON.parse(JSON.stringify(this.props.datas))
        this.node_id = this.props.node_id;
        onWillUpdateProps(async (nextProps) => {
            this.values = JSON.parse(JSON.stringify(nextProps.datas))
            this.node_id = nextProps.node_id;
            this.state.isDirty = false;
        });
    }

    async _onSave() {
        const model_name = this.props.model_name;

        const {
            name, ttype_copy, in_action, out_action, approval_type, in_count, out_count,
            job_id, employee_ids, field_ids, out_condition, in_condition, service_out_action
        } = this.values;

        if (!name)
            return this._showNotify('Please enter the node name')
        if (!ttype_copy)
            return this._showNotify('Please select the node type')
        if (!in_condition)
            return this._showNotify('Please select the incoming constraint')
        if(in_condition === 'some' && parseInt(in_count) <= 0)
            return this._showNotify('Preceding approved count must be greater than 0')

        if (ttype_copy === 'step') {
            if (!approval_type)
                return this._showNotify('Please select the approval type')
            if (!out_condition)
                return this._showNotify('Please select the outgoing constraint')
            if(out_condition === 'some' && parseInt(out_count) <= 0)
                return this._showNotify('Approved count must be greater than 0')
            if (approval_type === 'jobs' && !job_id)
                return this._showNotify('Please select the job position')
            if (approval_type === 'employees' && (!employee_ids || !employee_ids.length))
                return this._showNotify('Please select the approvers')
            if (approval_type === 'field' && (!field_ids || !field_ids.length))
                return this._showNotify('Please select the approval field')
        } else {
            if (!service_out_action)
                return this._showNotify('Please enter the outgoing condition or action')

            const {state, msg} = await this.orm.call('web.approval.node', 'check_service_out_action',
                [model_name, service_out_action]);
            if (state === 0)
                return this._showNotify(msg)
        }

        // 校验Incoming Action和Outgoing Action
        if(in_action){
            const res = await this._checkAction(model_name, in_action, 'Incoming Action')
            if(res) return
        }
        if (out_action) {
            const res = await this._checkAction(model_name, out_action, 'Outgoing Action')
            if(res) return
        }

        const datas = {...this.values}
        this.env.bus.trigger('graph_update', {id: this.node_id, datas});
        this.state.isDirty = false;
    }

    _onUpdate({detail}) {
        Object.assign(this.values, detail)
        this.state.isDirty = true;
    }

    async _checkAction(model_name, action, name) {
        const {state, msg} = await this.orm.call('web.approval.node', 'check_action',
            [model_name, action, name]);
        if (state === 0)
            return this._showNotify(msg)
    }

    _showNotify(message) {
        this.notificationService.add(
            message,
            {type: "warning", sticky: false,}
        );
        return true
    }
}
NodeInfoSave.template = 'web_approval.NodeInfoSave';

class NodeInfo extends Component {
    props = useProps();  // Owl 3: props are exposed only through useProps
    setup() {
        super.setup()
        this.state = proxy({node_id: this.props.node_id})
        this.viewService = useService("view");
        onWillStart(this._onWillStart);
        // Odoo 19 Record 通过 hooks.onRecordChanged 通知字段变更（不再支持 onRecordChanged prop）
        this.hooks = {
            onRecordChanged: this.onRecordChanged.bind(this),
        };
        this.initialValues = {...this.props.datas, model_name: this.props.model_name}
        onWillUpdateProps(async (nextProps) => {
            this.initialValues = {...nextProps.datas, model_name: this.props.model_name}
            this.state.node_id = nextProps.node_id
        });
    }

    async _onWillStart() {
        const resModel = 'web.approval.node';

        const {fields, relatedModels, views: {form: {arch}}} = await this.viewService.loadViews({
            context: {},
            resModel,
            views: [[this.props.formViewId, 'form']]
        })
        this.fields = fields;

        const archXmlDoc = parseXML(arch.replace(/&amp;nbsp;/g, nbsp));
        const viewProps = {
            arch: archXmlDoc,
            fields: fields,
            relatedModels: markRaw(relatedModels),
            resModel,
        }

        const view = viewRegistry.get('form');  // listView

        const {archInfo} = view.props(viewProps, view)
        const {activeFields} = extractFieldsFromArchInfo(
            archInfo,
            fields
        );
        this.activeFields = activeFields;
        this.archInfo = archInfo;
    }

    evalDomainFromRecord(record, expr) {
        // Odoo 19: evalDomain removed; use Domain.contains instead
        return new Domain(expr).contains(record.evalContext);
    }

    get mode() {
        return this.props.state === 'draft' ? 'edit' : 'readonly'
    }

    onRecordChanged(record, changes) {
        this.env.bus.trigger('diagram_update', changes)
    }
}
NodeInfo.template = 'web_approval.NodeInfo';
NodeInfo.components = {Record, Field, NodeInfoSave};


class LinkInfoSave extends Component {
    props = useProps();  // Owl 3: props are exposed only through useProps
    setup() {
        super.setup()
        this.state = proxy({
            isDirty: false,
        });
        this.orm = useService("orm");
        this.notificationService = useService("notification");
        useBus(this.env.bus, "diagram_update", this._onUpdate.bind(this));
        this.values = JSON.parse(JSON.stringify(this.props.datas))
        this.link_id = this.props.link_id;
        onWillUpdateProps(async (nextProps) => {
            this.values = JSON.parse(JSON.stringify(nextProps.datas))
            this.link_id = nextProps.link_id;
            this.state.isDirty = false;
        });
    }

    async _onSave() {
        const model_name = this.props.model_name;

        const {condition} = this.values;

        // 校验Incoming Action和Outgoing Action
        if (condition) {
            const {state, msg} = await this.orm.call('web.approval.link', 'check_condition',
                [model_name, condition]);
            if (state === 0)
                return this._showNotify(msg)
        }

        const datas = {...this.values}
        this.env.bus.trigger('graph_update', {id: this.link_id, datas});
        this.state.isDirty = false;
    }

    _onUpdate({detail}) {
        this.state.isDirty = true;

        const {condition} = detail;
        this.values.condition = condition;
    }

    _showNotify(message) {
        this.notificationService.add(message, {type: "warning"});
    }
}
LinkInfoSave.template = 'web_approval.LinkInfoSave';

class LinkInfo extends Component {
    props = useProps();  // Owl 3: props are exposed only through useProps
    setup() {
        super.setup()
        this.state = proxy({link_id: this.props.link_id})
        this.viewService = useService("view");
        onWillStart(this._onWillStart);
        this.hooks = {
            onRecordChanged: this.onRecordChanged.bind(this),
        };
        this.initialValues = {condition: this.props.datas.condition || ''}
        onWillUpdateProps(async (nextProps) => {
            this.initialValues = {condition: nextProps.datas.condition || ''}
            this.state.link_id = nextProps.link_id
        });
    }

    async _onWillStart() {
        const resModel = 'web.approval.link';
        const {fields, relatedModels, views: {form: {arch}}} = await this.viewService.loadViews({
            context: {},
            resModel,
            views: [[this.props.formViewId, 'form']]
        })
        this.fields = fields;  // markRaw:使被reactive忽略

        const archXmlDoc = parseXML(arch.replace(/&amp;nbsp;/g, nbsp));
        const viewProps = {
            arch: archXmlDoc,
            fields: fields,
            relatedModels: markRaw(relatedModels),
            resModel,
        }

        const view = viewRegistry.get('form');  // listView
        const {archInfo} = view.props(viewProps, view)
        const {activeFields} = extractFieldsFromArchInfo(
            archInfo,
            fields
        );

        this.activeFields = activeFields;
        this.archInfo = archInfo;
    }

    onRecordChanged(record, changes) {
        this.env.bus.trigger('diagram_update', changes)
    }

    get mode() {
        return this.props.state === 'draft' ? 'edit' : 'readonly'
    }
}
LinkInfo.template = 'web_approval.LinkInfo';
LinkInfo.components = {Record, Field, LinkInfoSave};



export default class FlowDiagramInfo extends Component {
    props = useProps();  // Owl 3: props are exposed only through useProps
    setup() {
        super.setup()
        this.state = proxy({
            ttype: null, // 可能的值： node、edge
            id: null,  // 节点或链接的id
            datas: null,
            node_form_view_id: null,
            link_form_view_id: null
        });
        useBus(this.env.bus, "showInfo", this._onShowInfo.bind(this));
        useBus(this.env.bus, "clearInfo", this._onClearInfo.bind(this));
    }

    _onShowInfo({detail: {ttype, id, datas, node_form_view_id, link_form_view_id}}) {

        if (id !== this.state.id)
            Object.assign(this.state, {ttype, id, datas, node_form_view_id, link_form_view_id})
    }

    _onClearInfo({detail}) {
        if ((detail && detail.id === this.state.id) || !detail)
            Object.assign(this.state, {ttype: null, id: null, datas: null})
    }
}
FlowDiagramInfo.template = 'web_approval.FlowDiagramInfo';
FlowDiagramInfo.components = {NodeInfo, LinkInfo}
