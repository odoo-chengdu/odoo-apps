/** @odoo-module **/

import {Component, useState} from "@odoo/owl";
import FlowControlPanel from './flow_control_panel';
import FlowDiagram from './flow_diagram';
import FlowDiagramInfo from './flow_diagram_info';

export class Flow extends Component{
}
Flow.template = 'web_approval.Flow';
Flow.props = {
    record: Object,
};
Flow.components = {
    FlowControlPanel,
    FlowDiagram,
    FlowDiagramInfo
}