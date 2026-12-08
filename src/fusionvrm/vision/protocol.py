import base64
import uuid

MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_TEXT = 40000

def attachment_event(data, mime=None):
    if mime is None:
        if not isinstance(data,str) or not data.strip() or len(data)>MAX_TEXT:
            raise ValueError('テキストが空，または40000文字を超えています')
        content={'type':'input_text','text':data}
    else:
        if mime not in ('image/jpeg','image/png') or not data or len(data)>MAX_IMAGE_BYTES:
            raise ValueError('画像形式またはサイズが不正です（最大2 MiB）')
        content={'type':'input_image','image_url':'data:'+mime+';base64,'+base64.b64encode(data).decode('ascii')}
    ident='item_'+uuid.uuid4().hex[:24]
    return {'type':'conversation.item.create','event_id':'event_'+uuid.uuid4().hex[:24],
            'item':{'id':ident,'type':'message','role':'user','content':[content]}}

def attachment_status(event, request):
    if event.get('type') in ('conversation.item.created','conversation.item.added','conversation.item.done') and (event.get('item') or {}).get('id')==request['item']['id']:
        return 'accepted'
    if event.get('type')=='error' and (event.get('error') or {}).get('event_id')==request['event_id']:
        return 'rejected'
    return None


def delete_event(item_id):
    return {'type':'conversation.item.delete','event_id':'event_'+uuid.uuid4().hex[:24],'item_id':item_id}


def operation_status(event, request):
    if request['type']=='conversation.item.delete':
        if event.get('type')=='conversation.item.deleted' and event.get('item_id')==request['item_id']:
            return 'accepted'
        if event.get('type')=='error' and (event.get('error') or {}).get('event_id')==request['event_id']:
            return 'rejected'
        return None
    return attachment_status(event,request)


class CameraHistory:
    """One camera image per transport; never delete ordinary attachments."""
    def __init__(self):
        self.item_id=None
        self.error=None

    async def clear(self,exchange):
        self.error=None
        if self.item_id:
            if await exchange(delete_event(self.item_id)) != 'accepted':
                self.error='delete_failed'
                return False
            self.item_id=None
        return True

    async def replace(self,request,exchange):
        # Delete first: never introduce a second image if deletion is unsupported.
        self.error=None
        if not await self.clear(exchange):return False
        # Remember uncertain sends too, so the next attempt cannot accumulate images.
        self.item_id=request['item']['id']
        status=await exchange(request)
        if status=='rejected':self.item_id=None;self.error='create_rejected'
        return status=='accepted'
