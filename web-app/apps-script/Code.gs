const ROOT_FOLDER_ID = 'YOUR_DRIVE_FOLDER_ID';

function setup() {
  const folder = DriveApp.getFolderById(ROOT_FOLDER_ID);
  folder.getName();
  const props = PropertiesService.getScriptProperties();
  if (!props.getProperty('UPLOAD_KEY')) {
    props.setProperty('UPLOAD_KEY', Utilities.getUuid() + Utilities.getUuid());
  }
  console.log('Setup complete');
}

function doPost(e) {
  const lock = LockService.getScriptLock();
  try {
    const data = JSON.parse(e.postData.contents);
    const key = PropertiesService.getScriptProperties().getProperty('UPLOAD_KEY');
    if (!key || data.key !== key) {
      return reply({ok: false, error: 'unauthorized'});
    }
    if (data.check === true) {
      return reply({ok: true, capabilities: ['dated-subfolders-v1']});
    }
    const subfolder = data.subfolder === undefined ? '' : data.subfolder;
    if (typeof subfolder !== 'string' ||
        (subfolder && !/^\d{4}-\d{2}-\d{2}$/.test(subfolder))) {
      return reply({ok: false, error: 'invalid_request'});
    }
    const label = typeof data.label === 'string' ? data.label.trim() : '';
    if (!label || label.length > 128 ||
        typeof data.filename !== 'string' ||
        !/^[A-Za-z0-9_.-]+\.jpg$/.test(data.filename) ||
        typeof data.image !== 'string' || data.image.length > 8000000) {
      return reply({ok: false, error: 'invalid_request'});
    }
    const bytes = Utilities.base64Decode(data.image);
    if (bytes.length < 3 || (bytes[0] & 255) !== 255 ||
        (bytes[1] & 255) !== 216 || (bytes[2] & 255) !== 255) {
      return reply({ok: false, error: 'invalid_image'});
    }
    lock.waitLock(10000);
    const root = DriveApp.getFolderById(ROOT_FOLDER_ID);
    const folders = root.getFoldersByName(label);
    let folder = folders.hasNext() ? folders.next() : root.createFolder(label);
    const folderPath = [label];
    if (subfolder) {
      const children = folder.getFoldersByName(subfolder);
      folder = children.hasNext() ? children.next() : folder.createFolder(subfolder);
      folderPath.push(subfolder);
    }
    const files = folder.getFilesByName(data.filename);
    const file = files.hasNext() ? files.next() :
      folder.createFile(Utilities.newBlob(bytes, 'image/jpeg', data.filename));
    return reply({ok: true, fileId: file.getId(), folderPath: folderPath});
  } catch (error) {
    return reply({ok: false, error: 'upload_failed'});
  } finally {
    if (lock.hasLock()) lock.releaseLock();
  }
}

function reply(data) {
  return ContentService.createTextOutput(JSON.stringify(data))
    .setMimeType(ContentService.MimeType.JSON);
}
