// Устойчивые результаты накапливаются в слова; при смене класса не нужна пауза с убранной рукой.
export class WordStream {
  constructor(){this.clear();}
  clear(){this.words=[];this.candidate=null;this.hits=0;this.last=null;this.silence=0;this.lastAt=-Infinity;}
  push(result,now){
    if(!result.accepted){this.candidate=null;this.hits=0;this.silence++;if(this.silence>=3)this.last=null;return null;}
    this.silence=0;
    if(this.candidate===result.label)this.hits++;else{this.candidate=result.label;this.hits=1;}
    if(this.hits>=3 && result.label!==this.last && now-this.lastAt>=600){
      this.last=result.label;this.lastAt=now;this.words.push(result.word);if(this.words.length>100)this.words.shift();return result.word;
    }
    return null;
  }
}
