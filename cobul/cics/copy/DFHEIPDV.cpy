      * For a CICS program without a LINKAGE SECTION (cobul stage 5):
      * the parameters CICS passes, and the division header.
       LINKAGE SECTION.
       COPY DFHEIBLK.
       01  DFHCOMMAREA      PIC X.
       PROCEDURE DIVISION USING DFHEIBLK DFHCOMMAREA.
