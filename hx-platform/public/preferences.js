export function panelPreferences(value){
  return {refreshSeconds:[10,20,60].includes(value?.refreshSeconds)?value.refreshSeconds:20,motion:value?.motion==='off'?'off':'system'};
}
export function readPreferences(storage){try{return panelPreferences(JSON.parse(storage.getItem('hx-panel-preferences')));}catch{return panelPreferences();}}
