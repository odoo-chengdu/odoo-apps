/** @odoo-module **/
import {useBus, useService} from "@web/core/utils/hooks";
import {signal, onMounted, Component, onWillStart, useProps} from "@odoo/owl";
import {_t} from "@web/core/l10n/translation";

const {Graph, Shape} = window.X6;
const {
    X6PluginTransform: {Transform},
    X6PluginSnapline: {Snapline},
    X6PluginSelection: {Selection},
} = window;

const portsAttrs = {
    circle: {
        r: 4,
        magnet: true,
        stroke: '#5F95FF',
        strokeWidth: 1,
        fill: '#fff',
        style: {visibility: 'hidden'},
    }
}

const ports = {
    groups: {
        top: {position: 'top', attrs: portsAttrs},
        right: {position: 'right', attrs: portsAttrs},
        bottom: {position: 'bottom', attrs: portsAttrs},
        left: {position: 'left', attrs: portsAttrs},
    },
    items: [
        {group: 'top', id: 'port_top'},
        {group: 'right', id: 'port_right'},
        {group: 'bottom', id: 'port_bottom'},
        {group: 'left', id: 'port_left'},
    ],
}

Graph.registerNode('start_event', {
    inherit: 'circle',
    attrs: {
        body: {
            strokeWidth: 2,
            stroke: '#2E9E5B',
            fill: '#E6F6EC',
            label: {
                fontSize: 12,
                fill: '#262626',
            },
        },
    },
    ports: {...ports},
}, true)

Graph.registerNode('end_event', {
    inherit: 'circle',
    attrs: {
        body: {
            strokeWidth: 4,
            stroke: '#D9534F',
            fill: '#FBEAEA',
        },
        label: {
            fontSize: 12,
            fill: '#262626',
        },
    },
    ports: {...ports},
}, true)

Graph.registerNode('activity', {
    inherit: 'rect',
    markup: [
        {
            tagName: 'rect',
            selector: 'body',
        },
        // {
        //     tagName: 'image',
        //     selector: 'img',
        // },
        {
            tagName: 'text',
            selector: 'label',
        },
    ],
    attrs: {
        body: {
            rx: 10,
            ry: 10,
            stroke: '#3B6FD8',
            fill: '#EAF1FD',
            strokeWidth: 1.5,
        },
        // img: {
        //     x: 6,
        //     y: 6,
        //     width: 16,
        //     height: 16,
        //     'xlink:href': '/web_approval/static/src/img/user_task.png',
        // },
        label: {
            fontSize: 14,
            fontWeight: 600,
            fill: '#1F2D3D',
            textWrap: {
                width: '90%',
                height: '80%',
                ellipsis: true,
                breakWord: true,
            }
        },
    },
    ports: {...ports},
}, true)

Graph.registerEdge('bpmn-edge', {
    inherit: 'edge',
    attrs: {
        line: {
            stroke: '#7A8BA3',
            strokeWidth: 2,
            // 箭头
            targetMarker: {
                name: 'block',
                width: 12,
                height: 8,
            },
        },
    },
}, true)


// Start/End node labels are shown in the user's language (stored names stay Start/End)
const NODE_NAMES = {'Start': () => _t('Start'), 'End': () => _t('End')};
function nodeLabel(item) {
    const data = item.data || {};
    let label = item.label || '';
    const m = /^(\d+)\.(.*)$/.exec(label);
    let name = m ? m[2] : label;
    name = NODE_NAMES[name] ? NODE_NAMES[name]() : name;
    label = name;
    return label;
}

// 节点宽度随名称长度增加，避免长名称被截断成「...」
function labelWidthFor(label) {
    let w = 0;
    for (const ch of String(label || '')) {
        w += ch.charCodeAt(0) > 255 ? 15 : 8;
    }
    return Math.ceil(w / 0.9) + 20;
}

let virtualCellId = 100000;

export default class FlowDiagram extends Component {
    props = useProps();  // Owl 3: props are exposed only through useProps
    setup() {
        super.setup()

        this.orm = useService("orm");
        this.diagramRef = signal.ref();

        this._onGraphChanged = this._onGraphChanged.bind(this)
        this._graphAddTools = this._graphAddTools.bind(this)
        this._graphRemoveTools = this._graphRemoveTools.bind(this)
        this._onGraphValidateEdge = this._onGraphValidateEdge.bind(this)
        this._onCellClick = this._onCellClick.bind(this)
        this._onBlankClick = this._onBlankClick.bind(this)
        this._onCellRemoved = this._onCellRemoved.bind(this)
        this._onNodeResize = this._onNodeResize.bind(this)
        this._onEdgeAdded = this._onEdgeAdded.bind(this)

        useBus(this.env.bus, "graph_save", this._onGraphSave.bind(this));
        useBus(this.env.bus, "graph_saved", this._onGraphSaved.bind(this));
        useBus(this.env.bus, "graph_update", this._onGraphUpdate.bind(this));

        onWillStart(this._onWillStart);
        onMounted(this._onMounted)
    }

    async _onWillStart() {
        const {flow_id} = this.props;
        this.graphData = await this.orm.call('web.approval.flow', 'get_graph_data', [flow_id], {});
    }

    _onMounted() {
        const graph = new Graph({
            container: this.diagramRef(),
            grid: true,
            mousewheel: {
                enabled: true,
                zoomAtMousePosition: true,
                modifiers: 'ctrl',
                minScale: 0.5,
                maxScale: 3,
            },
            panning: true,  // 画布是否可平移
            autoResize: true,
            connecting: {
                router: 'manhattan',
                connector: {
                    name: 'rounded',
                    args: {radius: 16},
                },
                anchor: 'center',  // 当边接到节点时，通过anchor来指定被连接的节点的锚点，默认为center
                connectionPoint: 'anchor',
                allowBlank: false,  // 是否允许连接到画布空白位置的点
                allowMulti: false, // 是否允许要同起始节点和终止节点之间创建多条边，默认为true
                allowLoop: false,  // 是否允许循环连线
                allowNode: true, // 是否允许边链接到节点，默认为true
                allowEdge: false,  // 是否允许边链接到另一个边，默为为true
                allowPort: true,  // 是否允许链接到连接桩
                highlight: true,  // 拖动边时，是否高亮显示所有可用的连接桩或节点，默认为false
                snap: {radius: 40},  // 连线过程中，距离节点或连接桩40px时会触发自动吸附
                // createEdge() {
                //     return new Shape.Edge({
                //         attrs: {
                //             line: {
                //                 stroke: '#A2B1C3',
                //                 strokeWidth: 2,
                //                 targetMarker: {
                //                     name: 'block',
                //                     width: 12,
                //                     height: 8,
                //                 },
                //             },
                //         },
                //         zIndex: 0,
                //     })
                // },  // 边接过程中创建新的边
                // validateMagnet(){
                //     return true
                // },  // 点击magnet时，根据validateMagnet返回值来判断是否新增边，触发时机是magnet被按下，如果返回false，则没有任何反应，如果返回true，会在当前magnet创建一条新的边
                // validateConnection({targetMagnet}) {
                //     return !!targetMagnet
                // },  // 在移动边的时侯判断连接是否有效，如果返回false，当鼠标放开的时侯，不会连接到当前元素，否则会连接到
                createEdge: this._onGraphCreateEdge,  // 边接过程中创建新的边
                validateEdge: this._onGraphValidateEdge, // 不允许源节点为结束节点
            },
        })

        graph.use(new Snapline({enabled: true}))
        graph.use(new Selection({
            enabled: true,
            multiple: false,
            rubberband: false,  // 是否启用框选节点功能
            showNodeSelectionBox: false,  // 是否显示节点的选择框
            showEdgeSelectionBox: false,  // 是否显示边的选择框
            className: '',
        }))
        graph.use(new Transform({resizing: true, rotating: false,}))

        const cells = []
        this.graphData.nodes.forEach((item) => {
            if (item.shape === 'bpmn-edge') {
                cells.push(graph.createEdge(item))
            } else {
                item.label = nodeLabel(item)
                if (item.shape === 'activity') {
                    item.width = Math.max(item.width || 0, 150, labelWidthFor(item.label))
                    item.height = Math.max(item.height || 0, 64)
                } else {
                    item.width = Math.max(item.width || 0, 64)
                    item.height = Math.max(item.height || 0, 64)
                }
                cells.push(graph.createNode(item))
            }
        })
        graph.resetCells(cells)
        graph.zoomToFit({padding: 40, maxScale: 1.2, preserveAspectRatio: true})
        graph.centerContent()

        // 显示隐藏连接桩、添加或移除删除按钮、添加节点按钮
        graph.on('cell:mouseenter', this._graphAddTools)
        graph.on('cell:mouseleave', this._graphRemoveTools)

        // 高亮选中的边
        graph.on('cell:click', this._onCellClick)
        graph.on('blank:click', this._onBlankClick)

        // 节点或表的属性或数据发生改变，使能保存数据
        // graph.on('change:data', this._onGraphChanged)  // 数据改变，好象不起作用，直接在_onGraphUpdate中处理
        graph.on('node:moved', this._onGraphChanged)  // 位置改变
        graph.on('node:added', this._onGraphChanged)  // 添加
        graph.on('edge:connected', this._onGraphChanged)
        graph.on('cell:removed', this._onCellRemoved)  // 删除
        graph.on('node:change:size', this._onNodeResize)  // 节点大小改变

        // 添加边
        graph.on('edge:added', this._onEdgeAdded)

        this.graph = graph
    }

    // 边接过程中创建新的边
    _onGraphCreateEdge() {
        return new Shape.Edge({
            attrs: {
                line: {
                    stroke: '#7A8BA3',
                    strokeWidth: 2,
                    targetMarker: {
                        name: 'block',
                        width: 12,
                        height: 8,
                    },
                },
            },
            zIndex: 0,
        })
    }

    _onNodeResize() {
        this.env.bus.trigger('show_graph_save')
    }

    _onGraphUpdate({detail: {id, datas}}) {
        const cell = this.graph.getCellById(id)
        cell.setData(JSON.parse(JSON.stringify(datas)), {silent: false})
        if (cell.isNode()) {
            const {id, name} = datas;
            const base = name;
            cell.setLabel(nodeLabel({label: base, shape: 'activity', data: datas}))
        }

        if (cell.isEdge()) {
            const labels = cell.getLabels();
            if (datas['condition']) {
                if (!labels.length) {
                    cell.appendLabel({
                        'markup': [
                            {
                                'tagName': 'rect',
                                'selector': 'labelBody',
                            },
                            {
                                'tagName': 'text',
                                'selector': 'labelText',
                            }
                        ],
                        'attrs': {
                            'labelText': {
                                'text': 'Condition',
                                'fontSize': '10px',
                                'fill': '#ffa940',
                                'textAnchor': 'middle',
                                'textVerticalAnchor': 'middle',
                            },
                            'labelBody': {
                                'ref': 'labelText',
                                'refX': -5,
                                'refY': -4,
                                'refWidth': '100%',
                                'refHeight': '100%',
                                'refWidth2': 10,
                                'refHeight2': 8,
                                'stroke': '#ffa940',
                                'fill': '#fff',
                                'strokeWidth': 1,
                                'rx': 5,
                                'ry': 5
                            }
                        },
                        'position': {
                            'distance': 0.8,
                            'args': {
                                'keepGradient': true,
                                'ensureLegibility': true
                            }
                        }
                    })
                }
            } else {
                if (labels.length) {
                    cell.removeLabelAt(0)
                }
            }
        }

        this._onGraphChanged()
    }

    _onGraphSaved({detail: {newNodes}}) {
        if (newNodes && newNodes.length)
            newNodes.forEach(({id, label}) => {
                const cell = this.graph.getCellById(id)
                cell.setLabel(nodeLabel({label: label, shape: cell.shape, data: cell.getData() || {}}))
            })
    }

    _onGraphSave({detail: {callback}}) {
        callback(this.graph.toJSON())
    }

    _onCellRemoved(e) {
        this._onGraphChanged()
        this.env.bus.trigger('clearInfo', {id: e.cell.id});
    }

    _onBlankClick() {
        this._graphResetEdgeStoke()
        this.env.bus.trigger('clearInfo');
    }

    _onCellClick({cell}) {
        this._graphResetEdgeStoke()
        if (['edge', 'bpmn-edge'].includes(cell.shape)) {
            // 删除transform元素
            let el = document.querySelector('.x6-widget-transform')
            el && el.remove()
            el = document.querySelector('.x6-widget-selection')
            el && el.remove()
            cell.toFront()  // 前端显示
            // 高亮边和条件
            cell.attr('line/stroke', '#f00')
            const g = document.querySelector(`g[data-cell-id='${cell.id}']`).querySelector('.x6-edge-label')
            if (g) {
                const rect = g.querySelector('rect')
                rect.setAttribute('fill', 'red')
            }
        }

        const {env: {bus}} = this;
        if (['start_event', 'end_event'].includes(cell.shape)) {
            bus.trigger('clearInfo');
            return
        }

        const datas = cell.getData() || {};

        const {node_form_view_id, link_form_view_id} = this.graphData
        bus.trigger('showInfo', {
            id: cell.id,
            datas,
            ttype: cell.isNode() ? 'node' : 'edge',
            node_form_view_id,
            link_form_view_id
        });
    }

    // 非草稿状态或不允许创建边，不允许源节点为结束节点
    _onGraphValidateEdge({edge: {source: {cell: sourceId}, target: {cell: targetId}}}) {
        const {state} = this.props;

        if (state !== 'draft')
            return false;

        // 源节点不能是结束节点
        const source = this.graph.getCellById(sourceId)
        if (source.shape === 'end_event')
            return false

        // 目标节点不能是开始节点
        const target = this.graph.getCellById(targetId)
        if (target.shape === 'start_event')
            return false

        // 不允许开始节点与结束节点直连
        return !(source.shape === 'start_event' && target.shape === 'end_event');
    }

    _graphRemoveTools(ev) {
        const {cell, e: {currentTarget: target}} = ev;

        if (cell.isNode)
            this._showPorts(target, false)

        cell.removeTools()
    }

    _graphAddTools(ev) {
        const {cell, e: {currentTarget: target}} = ev;

        const {state} = this.props;
        if (state !== 'draft') return;
        const shape = cell.shape;
        const tools = [];

        if (cell.isNode())
            this._showPorts(target, true)

        // 添加节点
        if (['start_event', 'activity'].includes(shape))
            tools.push({
                name: 'button',
                args: {
                    markup: [
                        {
                            tagName: 'image',
                            selector: 'icon',
                            attrs: {
                                width: 12,
                                height: 12,
                                'xlink:href': '/web_approval/static/src/img/add_task.png',
                                cursor: 'pointer',
                            },
                        },
                    ],
                    x: '100%',
                    y: 0,
                    offset: {x: -18, y: 6},
                    onClick: this._onGraphAddNode.bind(this, target),
                },
            })

        // 删除节点
        if (shape === 'activity')
            tools.push({
                name: 'button-remove',
                args: {
                    x: 12,
                    y: 12,
                }
            })

        // 删除边
        if (['edge', 'bpmn-edge'].includes(shape))
            tools.push({name: 'button-remove'})

        cell.addTools(tools)
    }

    // 添加新的节点
    _onGraphAddNode(target, {cell}) {
        this._showPorts(target, false)
        const {x, y} = cell.getProp('position')

        this.graph.addNode({
            shape: 'activity',
            x: x + 200,
            y: y,
            width: 100,
            height: 60,
            label: 'New Node',
            // 默认值
            data: {
                id: virtualCellId++,
                name: 'New Node',
                ttype_copy: 'step',
                in_action: false,
                out_action: false,

                allow_custom_employee: true,
                allow_turn_to: true,
                allow_increase: true,
                approval_type: false,
                job_id: false,
                employee_ids: [],
                field_ids: [],
                out_condition: 'all',
                out_count: false,
                in_condition: 'all',
                in_count: false,
                form_view_id: false,
                service_out_action: false

            }
        })
    }

    // 添加边
    _onEdgeAdded({edge}){
        edge.setData({
            id: virtualCellId++,
            condition: '',
        })
    }

    _graphResetEdgeStoke() {
        this.graph.getEdges().forEach(edge => {
            // 重置边和边的条件显示
            edge.attr('line/stroke', '#7A8BA3')
            const g = document.querySelector(`g[data-cell-id='${edge.id}']`).querySelector('.x6-edge-label')
            if (g) {
                const rect = g.querySelector('rect')
                rect.setAttribute('fill', 'white')
            }

        })
    }

    // 节点或表的属性或数据发生改变，使能保存数据
    _onGraphChanged() {
        this.env.bus.trigger('show_graph_save')
    }

    _showPorts(target, show) {
        const ports = target.querySelectorAll('.x6-port-body')

        for (let i = 0, len = ports.length; i < len; i += 1)
            ports[i].style.visibility = show ? 'visible' : 'hidden'
    }
}

FlowDiagram.template = 'web_approval.FlowDiagram';

