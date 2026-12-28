import{aJ as A,d as I,R as N,l as P,H as J,p as W,e as q,U as G,C as K,w as Q,a as X,at as Z,ac as ee,a0 as te,E as R}from"./element-plus-2d6296ba.js";import{_ as ae,a as se}from"./index-5297bf32.js";import{r as x,m as le,j as oe,al as b,z as U,A as ne,B as t,R as a,J as i,O as f,I as ie,M as de,u as m,P as g,D as B,n as re}from"./vue-vendor-46e0a241.js";import"./utils-05d79214.js";const ce={class:"review-view"},ue={class:"review-header"},pe={class:"header-left"},ve={class:"header-right"},me={class:"review-content"},_e={class:"metrics-cards"},fe={class:"metric-card"},ge={class:"metric-icon blue"},he={class:"metric-info"},ye={class:"metric-value"},xe={class:"metric-card"},we={class:"metric-icon green"},be={class:"metric-info"},ke={class:"metric-value"},$e={class:"metric-card"},Re={class:"metric-icon purple"},De={class:"metric-info"},Ce={class:"metric-value"},Me={class:"metric-card"},Ve={class:"metric-icon orange"},Se={class:"metric-info"},He={class:"metric-value"},Te={class:"metric-card"},je={class:"metric-icon cyan"},Fe={class:"metric-info"},Oe={class:"metric-value"},Le={class:"metric-card"},Ue={class:"metric-info"},Be={class:"metric-card"},Ee={class:"metric-icon red"},ze={class:"metric-info"},Ye={class:"metric-value"},Ae={class:"metric-card"},Ie={class:"metric-icon gray"},Ne={class:"metric-info"},Pe={class:"metric-value"},Je={class:"charts-section"},We={class:"chart-card"},qe={class:"chart-card"},Ge={class:"weekly-report-section"},Ke={class:"section-header"},Qe={class:"report-editor"},Xe={class:"report-actions"},Ze={__name:"ReviewView",setup(et){const k=x("week"),$=x([]),D=x(null),C=x(null),r=le({total:0,completed:0,completionRate:0,plannedHours:0,actualHours:0,deviation:0,overdueCount:0,avgOverdueDays:0}),h=x(""),M=x([]),_=x({planned:[],actual:[],labels:[]}),H=async()=>{var u,e,l,s;try{let d,c;const p=o=>{const y=o.getFullYear(),w=String(o.getMonth()+1).padStart(2,"0"),V=String(o.getDate()).padStart(2,"0");return`${y}-${w}-${V}`};if(k.value==="week"){const o=new Date,y=o.getDay()||7,w=new Date(o);w.setDate(o.getDate()-y+1);const V=new Date(w);V.setDate(w.getDate()+6),d=p(w),c=p(V)}else if(k.value==="month"){const o=new Date;d=p(new Date(o.getFullYear(),o.getMonth(),1)),c=p(new Date(o.getFullYear(),o.getMonth()+1,0))}else $.value&&(d=$.value[0],c=$.value[1]);const n=await se.personalPlan.getReviewStats({date_from:d,date_to:c});Object.assign(r,{total:n.tasks_total??n.total??0,completed:n.tasks_completed??n.completed??0,completionRate:n.completionRate??n.completion_rate??0,plannedHours:n.planned_hours||0,actualHours:n.actual_hours||0,deviation:n.deviation||0,overdueCount:n.overdue_count??n.tasks_overdue??0,avgOverdueDays:n.avg_overdue_days||0});const v=Array.isArray(n.daily)?n.daily:[];_.value={labels:v.map(o=>o.label||o.date),planned:v.map(o=>o.planned_hours||0),actual:v.map(o=>o.actual_hours||0)};const Y=n.by_type&&typeof n.by_type=="object"?n.by_type:{},O=Object.entries(Y).map(([o,y])=>({name:o||"未分类",hours:Math.round((y.minutes||0)/60*10)/10})).filter(o=>o.hours>0),L=O.reduce((o,y)=>o+y.hours,0);M.value=O.map(o=>({...o,percentage:L?Math.round(o.hours/L*1e3)/10:0})),T(),await re(),F()}catch(d){console.error("加载复盘数据失败:",d),R.error(((e=(u=d.response)==null?void 0:u.data)==null?void 0:e.error)||((s=(l=d.response)==null?void 0:l.data)==null?void 0:s.message)||"加载复盘数据失败")}},T=()=>{const u=r.completed,e=r.total,l=r.completionRate;h.value=`工作总结

一、任务完成情况
当前区间计划任务 ${e} 项，已完成 ${u} 项，完成率 ${l}%。

二、已完成工作（请补充具体事项）


三、未完成原因（请补充）


四、工时统计
计划工时：${r.plannedHours}小时
实际耗时：${r.actualHours}小时
偏差：${r.deviation>=0?"+":""}${r.deviation}%

五、下周计划（请补充）


六、风险与问题
${r.overdueCount>0?`有 ${r.overdueCount} 个任务延期，平均延期 ${r.avgOverdueDays} 天，需要加强进度管理。`:"当前筛选区间暂无延期任务。"}
`},E=()=>{navigator.clipboard.writeText(h.value),R.success("已复制到剪贴板")},j=(u,e)=>{const l=URL.createObjectURL(u),s=document.createElement("a");s.href=l,s.setAttribute("download",e),document.body.appendChild(s),s.click(),document.body.removeChild(s),URL.revokeObjectURL(l)},S=u=>{const e=new Date().toISOString().slice(0,10);if(u==="pdf"){window.print();return}if(u==="csv"){const l="\uFEFF"+h.value.split(`
`).map(s=>`"${String(s).replace(/"/g,'""')}"`).join(`\r
`);j(new Blob([l],{type:"text/csv;charset=utf-8"}),`周报_${e}.csv`),R.success("CSV 已导出");return}if(u==="image"){const l=h.value.split(`
`),s=document.createElement("canvas"),d=s.getContext("2d"),c=24,p=32;s.width=900,s.height=Math.max(240,l.length*c+p*2),d.fillStyle="#ffffff",d.fillRect(0,0,s.width,s.height),d.fillStyle="#1f2937",d.font="16px sans-serif",l.forEach((n,v)=>{d.fillText(String(n).slice(0,110),p,p+v*c)}),s.toBlob(n=>{n&&(j(n,`周报_${e}.png`),R.success("图片已导出"))},"image/png")}},z=()=>{const u=new Blob([h.value],{type:"text/markdown"}),e=URL.createObjectURL(u),l=document.createElement("a");l.href=e,l.download=`周报_${new Date().toISOString().split("T")[0]}.md`,l.click(),URL.revokeObjectURL(e),R.success("导出成功")},F=()=>{if(D.value){if(!(_.value.planned.some(s=>s>0)||_.value.actual.some(s=>s>0))){D.value.innerHTML='<div class="chart-empty">当前区间暂无工时数据</div>';return}const e=Math.max(1,..._.value.planned,..._.value.actual),l=s=>Math.max(s>0?4:0,Math.round(s/e*140));D.value.innerHTML=`
      <div style="display: flex; align-items: flex-end; justify-content: space-around; height: 200px; padding: 20px; overflow-x: auto;">
        ${_.value.labels.map((s,d)=>`
          <div style="display: flex; flex-direction: column; align-items: center; gap: 8px; min-width: 42px;">
            <div style="display: flex; gap: 4px; align-items: flex-end; height: 160px;">
              <div title="计划 ${_.value.planned[d]} 小时" style="width: 18px; background: #409EFF; border-radius: 4px 4px 0 0; height: ${l(_.value.planned[d])}px;"></div>
              <div title="实际 ${_.value.actual[d]} 小时" style="width: 18px; background: #67c23a; border-radius: 4px 4px 0 0; height: ${l(_.value.actual[d])}px;"></div>
            </div>
            <span style="font-size: 12px; color: #909399;">${s}</span>
          </div>
        `).join("")}
      </div>
      <div style="display: flex; justify-content: center; gap: 24px; margin-top: 12px;">
        <div style="display: flex; align-items: center; gap: 6px;">
          <div style="width: 12px; height: 12px; background: #409EFF; border-radius: 2px;"></div>
          <span style="font-size: 12px; color: #606266;">计划工时</span>
        </div>
        <div style="display: flex; align-items: center; gap: 6px;">
          <div style="width: 12px; height: 12px; background: #67c23a; border-radius: 2px;"></div>
          <span style="font-size: 12px; color: #606266;">实际耗时</span>
        </div>
      </div>
    `}if(C.value){if(M.value.length===0){C.value.innerHTML='<div class="chart-empty">当前区间暂无标签工时</div>';return}const u=["#409EFF","#67c23a","#e6a23c","#f56c6c","#909399"];let e=0;C.value.innerHTML=`
      <div style="display: flex; align-items: center; padding: 20px; gap: 40px;">
        <div style="width: 140px; height: 140px; border-radius: 50%; background: conic-gradient(
          ${M.value.map((l,s)=>{const d=e;return e+=l.percentage,`${u[s%u.length]} ${d}% ${e}%`}).join(", ")}
        );"></div>
        <div style="flex: 1; display: flex; flex-direction: column; gap: 8px;">
          ${M.value.map((l,s)=>`
            <div style="display: flex; align-items: center; gap: 8px;">
              <div style="width: 12px; height: 12px; background: ${u[s%u.length]}; border-radius: 2px;"></div>
              <span style="flex: 1; font-size: 13px; color: #606266;">${l.name}</span>
              <span style="font-size: 13px; color: #909399;">${l.hours}小时 (${l.percentage}%)</span>
            </div>
          `).join("")}
        </div>
      </div>
    `}};return oe(()=>{H(),setTimeout(F,100)}),(u,e)=>{const l=b("el-radio-button"),s=b("el-radio-group"),d=b("el-date-picker"),c=b("el-icon"),p=b("el-button"),n=b("el-input");return U(),ne("div",ce,[t("div",ue,[t("div",pe,[a(s,{modelValue:k.value,"onUpdate:modelValue":e[0]||(e[0]=v=>k.value=v),size:"default"},{default:i(()=>[a(l,{value:"week"},{default:i(()=>[...e[6]||(e[6]=[f("本周",-1)])]),_:1}),a(l,{value:"month"},{default:i(()=>[...e[7]||(e[7]=[f("本月",-1)])]),_:1}),a(l,{value:"custom"},{default:i(()=>[...e[8]||(e[8]=[f("自定义",-1)])]),_:1})]),_:1},8,["modelValue"]),k.value==="custom"?(U(),ie(d,{key:0,modelValue:$.value,"onUpdate:modelValue":e[1]||(e[1]=v=>$.value=v),type:"daterange","range-separator":"至","start-placeholder":"开始日期","end-placeholder":"结束日期","value-format":"YYYY-MM-DD",onChange:H},null,8,["modelValue"])):de("",!0)]),t("div",ve,[a(p,{onClick:e[2]||(e[2]=v=>S("image"))},{default:i(()=>[a(c,null,{default:i(()=>[a(m(A))]),_:1}),e[9]||(e[9]=f(" 导出图片 ",-1))]),_:1}),a(p,{onClick:e[3]||(e[3]=v=>S("csv"))},{default:i(()=>[a(c,null,{default:i(()=>[a(m(I))]),_:1}),e[10]||(e[10]=f(" 导出CSV ",-1))]),_:1}),a(p,{onClick:e[4]||(e[4]=v=>S("pdf")),type:"primary"},{default:i(()=>[a(c,null,{default:i(()=>[a(m(N))]),_:1}),e[11]||(e[11]=f(" 导出PDF ",-1))]),_:1})])]),t("div",me,[t("div",_e,[t("div",fe,[t("div",ge,[a(c,null,{default:i(()=>[a(m(P))]),_:1})]),t("div",he,[t("div",ye,g(r.total),1),e[12]||(e[12]=t("div",{class:"metric-label"},"计划任务",-1))])]),t("div",xe,[t("div",we,[a(c,null,{default:i(()=>[a(m(J))]),_:1})]),t("div",be,[t("div",ke,g(r.completed),1),e[13]||(e[13]=t("div",{class:"metric-label"},"已完成",-1))])]),t("div",$e,[t("div",Re,[a(c,null,{default:i(()=>[a(m(W))]),_:1})]),t("div",De,[t("div",Ce,g(r.completionRate)+"%",1),e[14]||(e[14]=t("div",{class:"metric-label"},"完成率",-1))])]),t("div",Me,[t("div",Ve,[a(c,null,{default:i(()=>[a(m(q))]),_:1})]),t("div",Se,[t("div",He,g(r.plannedHours),1),e[15]||(e[15]=t("div",{class:"metric-label"},"总计划工时",-1))])]),t("div",Te,[t("div",je,[a(c,null,{default:i(()=>[a(m(G))]),_:1})]),t("div",Fe,[t("div",Oe,g(r.actualHours),1),e[16]||(e[16]=t("div",{class:"metric-label"},"实际耗时",-1))])]),t("div",Le,[t("div",{class:B(["metric-icon",r.deviation>=0?"green":"red"])},[a(c,null,{default:i(()=>[a(m(K))]),_:1})],2),t("div",Ue,[t("div",{class:B(["metric-value",r.deviation>=0?"positive":"negative"])},g(r.deviation>=0?"+":"")+g(r.deviation)+"% ",3),e[17]||(e[17]=t("div",{class:"metric-label"},"偏差",-1))])]),t("div",Be,[t("div",Ee,[a(c,null,{default:i(()=>[a(m(Q))]),_:1})]),t("div",ze,[t("div",Ye,g(r.overdueCount),1),e[18]||(e[18]=t("div",{class:"metric-label"},"延期任务",-1))])]),t("div",Ae,[t("div",Ie,[a(c,null,{default:i(()=>[a(m(X))]),_:1})]),t("div",Ne,[t("div",Pe,g(r.avgOverdueDays),1),e[19]||(e[19]=t("div",{class:"metric-label"},"平均延期天数",-1))])])]),t("div",Je,[t("div",We,[e[20]||(e[20]=t("h3",null,"计划vs实际工时对比",-1)),t("div",{class:"chart-container",ref_key:"barChartRef",ref:D},null,512)]),t("div",qe,[e[21]||(e[21]=t("h3",null,"标签耗时占比",-1)),t("div",{class:"chart-container",ref_key:"pieChartRef",ref:C},null,512)])]),t("div",Ge,[t("div",Ke,[e[23]||(e[23]=t("h3",null,"自动生成周报",-1)),a(p,{size:"small",onClick:E},{default:i(()=>[a(c,null,{default:i(()=>[a(m(Z))]),_:1}),e[22]||(e[22]=f(" 一键复制 ",-1))]),_:1})]),t("div",Qe,[a(n,{modelValue:h.value,"onUpdate:modelValue":e[5]||(e[5]=v=>h.value=v),type:"textarea",rows:10,placeholder:"周报内容..."},null,8,["modelValue"])]),t("div",Xe,[a(p,{onClick:T},{default:i(()=>[a(c,null,{default:i(()=>[a(m(ee))]),_:1}),e[24]||(e[24]=f(" 重新生成 ",-1))]),_:1}),a(p,{type:"primary",onClick:z},{default:i(()=>[a(c,null,{default:i(()=>[a(m(te))]),_:1}),e[25]||(e[25]=f(" 导出Markdown ",-1))]),_:1})])])])])}}},ot=ae(Ze,[["__scopeId","data-v-ef16cc03"]]);export{ot as default};
