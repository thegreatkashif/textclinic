/* Browser companion to TextClinic 0.2.0. MIT; no network or storage. */
const TextClinicBrowser = (() => {
  const bidi = new Set([... "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"]);
  const spaces = new Set([... "\u00a0\u2007\u202f"]);
  const control = c => /\p{Cc}/u.test(c) && !["\t","\r","\n"].includes(c);
  const classify = (c, i) => {
    if (c === "\ufeff") return [i === 0 ? "leading-bom":"embedded-bom","warning"];
    if (c === "\r") return ["non-lf-newline","info"];
    if (spaces.has(c)) return ["nonbreaking-space","info"];
    if (c === "\u200b") return ["zero-width-space","warning"];
    if (c === "\u200c" || c === "\u200d") return ["joiner","info"];
    if (bidi.has(c)) return ["bidi-control","warning"];
    if (c === "\u00ad") return ["soft-hyphen","info"];
    if (c === "\u2060") return ["word-joiner","info"];
    if (c === "\u2028" || c === "\u2029") return ["unicode-line-separator","info"];
    if (c === "\ufffd") return ["replacement-character","warning"];
    if (control(c)) return ["control-character","warning"];
    if (/\p{Cs}/u.test(c)) return ["unpaired-surrogate","warning"];
    return null;
  };
  function scan(text, limit=1000){
    let offset=0,line=1,column=1,previousCR=false,total=0,warnings=0;
    const findings=[], counts={};
    for(const c of text){
      const match=classify(c,offset);
      if(match){
        const [kind,severity]=match; total++; warnings+=severity==="warning"?1:0;
        counts[kind]=(counts[kind]||0)+1;
        if(findings.length<limit) findings.push({offset,line,column,codepoint:"U+"+c.codePointAt(0).toString(16).toUpperCase().padStart(4,"0"),kind,severity});
      }
      if(c==="\r"){line++;column=1;previousCR=true}
      else if(c==="\n"){if(!previousCR)line++;column=1;previousCR=false}
      else if(c==="\u2028"||c==="\u2029"){line++;column=1;previousCR=false}
      else {column++;previousCR=false}
      offset++;
    }
    return {findings,total,warnings,counts,truncated:total>findings.length};
  }
  function clean(text,options={}){
    const o={remove_leading_bom:true,normalize_newlines:true,...options};
    const changes=[];
    const record=(operation,count)=>{if(count)changes.push({operation,count})};
    const remove=(operation,fn)=>{let n=0; text=[...text].filter(c=>{if(fn(c)){n++;return false}return true}).join("");record(operation,n)};
    if(o.remove_leading_bom){const n=(text.match(/^\ufeff+/)||[""])[0].length;text=text.slice(n);record("remove-leading-bom",n)}
    if(o.normalize_newlines){const n=(text.match(/\r/g)||[]).length;text=text.replace(/\r\n?/g,"\n");record("normalize-newlines",n)}
    if(o.replace_nonbreaking_spaces){let n=0;text=[...text].map(c=>spaces.has(c)?(n++," "):c).join("");record("replace-nonbreaking-spaces",n)}
    if(o.remove_zero_width_space)remove("remove-zero-width-space",c=>c==="\u200b");
    if(o.remove_controls)remove("remove-controls",control);
    if(o.remove_bidi_controls)remove("remove-bidi-controls",c=>bidi.has(c));
    if(o.trim_line_endings){const old=text.length;text=text.replace(/[ \t]+(?=\r\n|\r|\n|(?![\s\S]))/g,"");record("trim-line-endings",old-text.length)}
    if(o.normalize_nfc){const normalized=text.normalize("NFC");record("normalize-nfc",Number(normalized!==text));text=normalized}
    return {text,changes};
  }
  return {scan,clean};
})();
if(typeof module!=="undefined")module.exports=TextClinicBrowser;
