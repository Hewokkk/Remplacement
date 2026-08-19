Attribute VB_Name = "ExportAccess"
Option Compare Database
Option Explicit

'==========================================================================
'  ExportAccess.bas
'
'  Deux routines pour sortir TOUT ce qui est utile a une reecriture,
'  SANS exporter la moindre donnee.
'
'  Installation :
'    Alt+F11  >  Fichier  >  Importer un fichier...  >  ExportAccess.bas
'    puis F5 sur la routine voulue (ou Alt+F8 depuis Access).
'
'  Adapter DOSSIER_SORTIE ci-dessous si besoin.
'==========================================================================

Private Const DOSSIER_SORTIE As String = "C:\Temp\ExportAccess\"


'--------------------------------------------------------------------------
'  1) A EXECUTER DEPUIS LE BACK-END  ("Tables GestionRemplacements.accdb")
'
'     Cree une nouvelle base ne contenant que la DEFINITION des tables
'     (champs, types, tailles, index, cles) : ZERO enregistrement.
'     Exporte aussi les relations dans un fichier texte, car
'     TransferDatabase ne les emporte pas.
'--------------------------------------------------------------------------
Public Sub ExporterStructureSeule()

    Dim db          As DAO.Database
    Dim dbCible     As DAO.Database
    Dim tdf         As DAO.TableDef
    Dim rel         As DAO.Relation
    Dim fld         As DAO.Field
    Dim cheminCible As String
    Dim cheminRel   As String
    Dim nbTables    As Long
    Dim f           As Integer

    PreparerDossier

    cheminCible = DOSSIER_SORTIE & "Structure_Tables.accdb"
    cheminRel = DOSSIER_SORTIE & "Relations.txt"

    On Error Resume Next
    If Dir(cheminCible) <> "" Then Kill cheminCible
    On Error GoTo 0

    ' Base cible vide
    Set dbCible = DBEngine.CreateDatabase(cheminCible, dbLangGeneral)
    dbCible.Close
    Set dbCible = Nothing

    Set db = CurrentDb

    ' --- Tables : structure uniquement (dernier argument = True) ---
    For Each tdf In db.TableDefs
        If Left$(tdf.Name, 4) <> "MSys" And Left$(tdf.Name, 1) <> "~" Then
            DoCmd.TransferDatabase acExport, "Microsoft Access", cheminCible, _
                                   acTable, tdf.Name, tdf.Name, True
            nbTables = nbTables + 1
        End If
    Next tdf

    ' --- Relations : export texte ---
    f = FreeFile
    Open cheminRel For Output As #f
    Print #f, "Relation" & vbTab & "TablePrimaire.Champ" & vbTab & _
              "TableEtrangere.Champ" & vbTab & "Attributs"
    For Each rel In db.Relations
        If Left$(rel.Name, 4) <> "MSys" Then
            For Each fld In rel.Fields
                Print #f, rel.Name & vbTab & _
                          rel.Table & "." & fld.Name & vbTab & _
                          rel.ForeignTable & "." & fld.ForeignName & vbTab & _
                          rel.Attributes
            Next fld
        End If
    Next rel
    Close #f

    Set db = Nothing

    MsgBox nbTables & " table(s) exportee(s) sans donnees." & vbCrLf & vbCrLf & _
           cheminCible & vbCrLf & cheminRel, vbInformation, "Structure exportee"

End Sub


'--------------------------------------------------------------------------
'  2) A EXECUTER DEPUIS LE FRONT-END  ("GestionRemplacements.accdb")
'
'     Exporte formulaires, etats, macros, modules VBA et requetes
'     en fichiers TEXTE lisibles. C'est la seule facon de sortir
'     les formulaires et etats d'Access.
'--------------------------------------------------------------------------
Public Sub ExporterToutEnTexte()

    Dim obj     As AccessObject
    Dim db      As DAO.Database
    Dim qdf     As DAO.QueryDef
    Dim nb      As Long

    PreparerDossier

    For Each obj In CurrentProject.AllForms
        Application.SaveAsText acForm, obj.Name, _
                               DOSSIER_SORTIE & "Form_" & Assainir(obj.Name) & ".txt"
        nb = nb + 1
    Next obj

    For Each obj In CurrentProject.AllReports
        Application.SaveAsText acReport, obj.Name, _
                               DOSSIER_SORTIE & "Report_" & Assainir(obj.Name) & ".txt"
        nb = nb + 1
    Next obj

    For Each obj In CurrentProject.AllMacros
        Application.SaveAsText acMacro, obj.Name, _
                               DOSSIER_SORTIE & "Macro_" & Assainir(obj.Name) & ".txt"
        nb = nb + 1
    Next obj

    For Each obj In CurrentProject.AllModules
        Application.SaveAsText acModule, obj.Name, _
                               DOSSIER_SORTIE & "Module_" & Assainir(obj.Name) & ".txt"
        nb = nb + 1
    Next obj

    Set db = CurrentDb
    For Each qdf In db.QueryDefs
        If Left$(qdf.Name, 1) <> "~" Then
            Application.SaveAsText acQuery, qdf.Name, _
                                   DOSSIER_SORTIE & "Query_" & Assainir(qdf.Name) & ".txt"
            nb = nb + 1
        End If
    Next qdf
    Set db = Nothing

    MsgBox nb & " objet(s) exporte(s) en texte." & vbCrLf & vbCrLf & _
           DOSSIER_SORTIE, vbInformation, "Export termine"

End Sub


'--------------------------------------------------------------------------
'  Utilitaires
'--------------------------------------------------------------------------
Private Sub PreparerDossier()
    Dim p As String, i As Long, morceaux As Variant, cumul As String

    morceaux = Split(DOSSIER_SORTIE, "\")
    cumul = morceaux(0)
    For i = 1 To UBound(morceaux)
        If Len(morceaux(i)) > 0 Then
            cumul = cumul & "\" & morceaux(i)
            If Dir(cumul, vbDirectory) = "" Then MkDir cumul
        End If
    Next i
End Sub

Private Function Assainir(ByVal s As String) As String
    Dim c As Variant
    For Each c In Array("\", "/", ":", "*", "?", """", "<", ">", "|")
        s = Replace(s, c, "_")
    Next c
    Assainir = s
End Function
