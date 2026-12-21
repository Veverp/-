import {FilesetResolver,HandLandmarker,PoseLandmarker} from '/static/vendor/mediapipe/vision_bundle.mjs';
export async function createTracker(){
  const files=await FilesetResolver.forVisionTasks('/static/vendor/mediapipe/wasm');
  const hands=await HandLandmarker.createFromOptions(files,{baseOptions:{modelAssetPath:'/static/vendor/mediapipe/hand_landmarker.task',delegate:'CPU'},runningMode:'VIDEO',numHands:2});
  const pose=await PoseLandmarker.createFromOptions(files,{baseOptions:{modelAssetPath:'/static/vendor/mediapipe/pose_landmarker_lite.task',delegate:'CPU'},runningMode:'VIDEO',numPoses:1});
  const canvas=document.createElement('canvas'),context=canvas.getContext('2d');
  return {
    detect(video,timestamp){
      const width=video.videoWidth||video.width,height=video.videoHeight||video.height;
      const scale=Math.min(1,640/Math.max(width,height));
      const w=Math.round(width*scale),h=Math.round(height*scale);
      if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
      context.drawImage(video,0,0,w,h);
      const handResult=hands.detectForVideo(canvas,timestamp),poseResult=pose.detectForVideo(canvas,timestamp);
      const row=Array(260).fill(0);
      for(let i=0;i<handResult.landmarks.length;i++){
        const slot=handResult.handedness[i][0].categoryName==='Left'?0:1;
        handResult.landmarks[i].forEach((p,j)=>{row[slot*63+j*3]=p.x;row[slot*63+j*3+1]=p.y;row[slot*63+j*3+2]=p.z;});row[126+slot]=1;
      }
      const landmarks=poseResult.landmarks[0];
      if(landmarks)landmarks.forEach((p,j)=>{row[128+j*4]=p.x;row[129+j*4]=p.y;row[130+j*4]=p.z;row[131+j*4]=p.visibility??0;});
      const bodyValid=!!landmarks&&[2,5,11,12].every(i=>(landmarks[i].visibility??0)>=.4);
      return {landmarks:handResult.landmarks,pose:landmarks,row,aspect:w/h,bodyValid};
    },
    close(){hands.close();pose.close();}
  };
}
