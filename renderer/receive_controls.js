// Convert the stop button's CSS bounds to the native input-mask grid.
export function buttonMaskRect(rect, viewportWidth, viewportHeight, w, h) {
    if (!rect || viewportWidth<=0 || viewportHeight<=0 || w<=0 || h<=0) return null;
    const x=Math.max(0,Math.floor(rect.left*w/viewportWidth));
    const y=Math.max(0,Math.floor(rect.top*h/viewportHeight));
    const right=Math.min(w,Math.ceil(rect.right*w/viewportWidth));
    const bottom=Math.min(h,Math.ceil(rect.bottom*h/viewportHeight));
    return right>x&&bottom>y?[x,y,right-x,bottom-y]:null;
}

// Only two visual states for permissions; availability affects the action, not colour.
export function controlStates(ear, camera, canCancel) {
    return {
        ear: {on:ear==='ready', disabled:ear==='connecting', title:({ready:'聴覚有効：クリックで無効',muted:'聴覚無効：クリックで有効',connecting:'接続中'})[ear]||'未接続：クリックでリアルタイムチャット開始'},
        camera: {on:camera==='ready', pending:camera==='starting', disabled:false, title:({ready:'カメラ有効：クリックで停止',muted:'撮影禁止：クリックで許可',starting:'カメラ起動確認中：クリックで中止'})[camera]||'カメラ未起動：クリックで開始・撮影許可'},
        stop: {on:!!canCancel, disabled:!canCancel, title:canCancel?'応答を中断':'中断する応答はありません'}
    };
}
