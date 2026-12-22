/** @odoo-module **/

import {Component, useProps} from "@odoo/owl";
import FlowControlPanel from './flow_control_panel';
import FlowDiagram from './flow_diagram';
import FlowDiagramInfo from './flow_diagram_info';

export class Flow extends Component{
    props = useProps();  // Owl 3: props are exposed only through useProps
}
Flow.template = 'web_approval.Flow';
Flow.components = {
    FlowControlPanel,
    FlowDiagram,
    FlowDiagramInfo
}